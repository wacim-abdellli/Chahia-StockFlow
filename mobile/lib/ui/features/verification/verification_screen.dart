import 'dart:async';
import 'dart:typed_data';

import 'package:flutter/material.dart';

import '../../../data/models/stockflow_models.dart';
import '../../../data/services/stockflow_api_client.dart';
import '../../core/theme.dart';

class VerificationScreen extends StatefulWidget {
  const VerificationScreen({
    super.key,
    required this.apiClient,
    required this.document,
    required this.activeBatch,
    this.initialImageBytes,
    this.initialImageDocId,
    required this.onDocumentUpdated,
    required this.onDocumentDeleted,
    required this.onBackToCapture,
    required this.onGoToDocuments,
    this.onAutoAttachedToBatch,
    this.onOpenBatchTab,
  });

  final StockFlowApiClient apiClient;
  final DocumentDetailModel? document;
  final BatchSummaryModel? activeBatch;
  final Uint8List? initialImageBytes;
  final String? initialImageDocId;
  final void Function(DocumentDetailModel updated) onDocumentUpdated;
  final void Function(String deletedDocId) onDocumentDeleted;
  final VoidCallback onBackToCapture;
  final VoidCallback onGoToDocuments;
  final void Function(BatchSummaryModel batch)? onAutoAttachedToBatch;
  final VoidCallback? onOpenBatchTab;

  @override
  State<VerificationScreen> createState() => _VerificationScreenState();
}

class _VerificationScreenState extends State<VerificationScreen> {
  final TextEditingController _paperBonCtrl = TextEditingController();
  List<SectionModel> _sections = const [];
  Uint8List? _imageBytes;
  String _imageKind = 'original';
  String? _loadedImageDocId;
  String? _loadedImageKind;
  bool _loadingImage = false;
  bool _busy = false;
  String? _busyMessage;
  bool _paperBonDirty = false;

  static const Set<String> _editableStatuses = {
    'draft',
    'needs_correction',
    'verified',
    'failed',
  };

  @override
  void initState() {
    super.initState();
    _loadSections();
    _syncFromWidget(forceImageReload: true);
  }

  @override
  void didUpdateWidget(covariant VerificationScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    final docChanged = oldWidget.document?.id != widget.document?.id;
    final verChanged = oldWidget.document?.version != widget.document?.version;
    if (docChanged || verChanged) {
      _syncFromWidget(forceImageReload: docChanged);
    }
  }

  @override
  void dispose() {
    _paperBonCtrl.dispose();
    super.dispose();
  }

  void _syncFromWidget({required bool forceImageReload}) {
    final doc = widget.document;
    if (doc == null) {
      _paperBonCtrl.clear();
      _paperBonDirty = false;
      _imageBytes = null;
      _loadedImageDocId = null;
      _loadedImageKind = null;
      return;
    }

    final nextText = doc.paperBonNumber ?? '';
    if (_paperBonCtrl.text != nextText) {
      _paperBonCtrl.text = nextText;
      _paperBonDirty = false;
    }

    if (forceImageReload) {
      if (widget.initialImageBytes != null &&
          widget.initialImageDocId == doc.id) {
        _imageBytes = widget.initialImageBytes;
        _imageKind = 'original';
        _loadedImageDocId = doc.id;
        _loadedImageKind = 'original';
        _loadingImage = false;
      } else {
        _imageBytes = null;
        _loadedImageDocId = null;
        _loadedImageKind = null;
        _imageKind = doc.hasOriginalImage ? 'original' : 'preprocessed';
        _loadDocumentImage();
      }
    }
  }

  Future<void> _loadSections() async {
    try {
      final list = await widget.apiClient.listSections();
      if (!mounted) return;
      setState(() => _sections = list);
    } catch (_) {
      // Errors surface if user retries or opens section selector.
    }
  }

  Future<void> _loadDocumentImage({bool force = false}) async {
    final doc = widget.document;
    if (doc == null) return;
    if (!doc.hasOriginalImage && !doc.hasPreprocessedImage) return;
    final kind = (_imageKind == 'preprocessed' && doc.hasPreprocessedImage)
        ? 'preprocessed'
        : 'original';
    if (!force &&
        _loadedImageDocId == doc.id &&
        _loadedImageKind == kind &&
        _imageBytes != null) {
      return;
    }

    setState(() => _loadingImage = true);
    try {
      final bytes = await widget.apiClient.fetchDocumentImage(doc.id, kind: kind);
      if (!mounted || widget.document?.id != doc.id) return;
      setState(() {
        _imageBytes = bytes;
        _loadedImageDocId = doc.id;
        _loadedImageKind = kind;
      });
    } catch (_) {
      // Image optional in UI; user can still inspect & edit extracted lines.
    } finally {
      if (mounted) setState(() => _loadingImage = false);
    }
  }

  bool get _isEditable {
    final doc = widget.document;
    return doc != null && _editableStatuses.contains(doc.status);
  }

  void _showSnack(String message) {
    if (!mounted) return;
    final messenger = ScaffoldMessenger.of(context);
    messenger.clearSnackBars();
    messenger.showSnackBar(
      SnackBar(
        content: Text(message),
        duration: const Duration(seconds: 2),
      ),
    );
  }

  Future<void> _updateHeader({
    int? sectionId,
    String? paperBonNumber,
    String? bonDate,
    bool? hasSignature,
    String? feedback,
  }) async {
    final doc = widget.document;
    if (doc == null || !_isEditable) return;
    setState(() {
      _busy = true;
      _busyMessage = 'Enregistrement…';
    });
    try {
      final updated = await widget.apiClient.updateHeader(
        documentId: doc.id,
        sectionId: sectionId,
        paperBonNumber: paperBonNumber,
        bonDate: bonDate,
        hasSignature: hasSignature,
      );
      if (!mounted) return;
      _paperBonDirty = false;
      widget.onDocumentUpdated(updated);
      if (feedback != null) _showSnack(feedback);
    } catch (err) {
      _showSnack(formatFriendlyError(err));
    } finally {
      if (mounted) {
        setState(() {
          _busy = false;
          _busyMessage = null;
        });
      }
    }
  }

  Future<void> _pickBonDate() async {
    final doc = widget.document;
    if (doc == null || !_isEditable) return;
    final initial =
        DateTime.tryParse(doc.bonDate ?? '') ?? DateTime.now();
    final picked = await showDatePicker(
      context: context,
      initialDate: initial,
      firstDate: DateTime(2020),
      lastDate: DateTime(2035),
    );
    if (picked == null || !mounted) return;
    final iso =
        '${picked.year}-${picked.month.toString().padLeft(2, '0')}-${picked.day.toString().padLeft(2, '0')}';
    await _updateHeader(bonDate: iso);
  }

  Future<void> _openLineEditor({DocumentLineModel? existingLine}) async {
    final doc = widget.document;
    if (doc == null || !_isEditable) return;
    await showModalBottomSheet<bool>(
      context: context,
      isScrollControlled: true,
      useSafeArea: true,
      backgroundColor: Colors.white,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(20)),
      ),
      builder: (_) => _LineEditorSheet(
        apiClient: widget.apiClient,
        documentId: doc.id,
        existingLine: existingLine,
        onSaved: (updated) => widget.onDocumentUpdated(updated),
      ),
    );
  }

  Future<void> _deleteLine(DocumentLineModel line) async {
    final doc = widget.document;
    if (doc == null || !_isEditable) return;
    setState(() {
      _busy = true;
      _busyMessage = 'Suppression…';
    });
    try {
      final updated = await widget.apiClient.deleteLine(
        documentId: doc.id,
        lineId: line.id,
      );
      if (!mounted) return;
      widget.onDocumentUpdated(updated);
    } catch (err) {
      _showSnack(formatFriendlyError(err));
    } finally {
      if (mounted) {
        setState(() {
          _busy = false;
          _busyMessage = null;
        });
      }
    }
  }

  Future<void> _reprocessOcr({int rotateDeg = 0}) async {
    final doc = widget.document;
    if (doc == null || doc.status == 'verified') return;
    setState(() {
      _busy = true;
      _busyMessage = rotateDeg != 0
          ? 'Rotation et lecture OCR…'
          : 'Nouvelle lecture OCR…';
    });
    try {
      final updated = await widget.apiClient.reprocessOcr(
        doc.id,
        rotateDeg: rotateDeg,
      );
      if (!mounted) return;
      widget.onDocumentUpdated(updated);
      _imageBytes = null;
      _loadedImageDocId = null;
      _loadedImageKind = null;
      await _loadDocumentImage(force: true);
      if (!mounted) return;
      _showSnack(
        rotateDeg != 0
            ? 'Photo pivotée et analysée.'
            : 'Analyse OCR terminée.',
      );
    } catch (err) {
      _showSnack(formatFriendlyError(err));
    } finally {
      if (mounted) {
        setState(() {
          _busy = false;
          _busyMessage = null;
        });
      }
    }
  }

  Future<void> _deleteCurrentBon() async {
    final doc = widget.document;
    if (doc == null) return;
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Supprimer ce Bon ?'),
        content: Text(
          'Le Bon ${doc.documentNumber} sera supprimé définitivement.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(ctx).pop(false),
            child: const Text('Annuler'),
          ),
          FilledButton(
            style: FilledButton.styleFrom(backgroundColor: StockFlowTheme.rose),
            onPressed: () => Navigator.of(ctx).pop(true),
            child: const Text('Supprimer'),
          ),
        ],
      ),
    );
    if (confirmed != true || !mounted) return;

    setState(() {
      _busy = true;
      _busyMessage = 'Suppression…';
    });
    try {
      await widget.apiClient.deleteDocument(doc.id);
      if (!mounted) return;
      widget.onDocumentDeleted(doc.id);
    } catch (err) {
      _showSnack(formatFriendlyError(err));
    } finally {
      if (mounted) {
        setState(() {
          _busy = false;
          _busyMessage = null;
        });
      }
    }
  }

  Future<void> _confirmDocument() async {
    final doc = widget.document;
    if (doc == null) return;

    // Validate clearly before server call so operator knows exact missing item.
    if (doc.sectionId == null) {
      _showSnack('Choisissez d\'abord une Section / Département.');
      return;
    }
    if (doc.lines.isEmpty) {
      _showSnack('Ajoutez au moins un article avant de confirmer.');
      return;
    }
    final unlinked = doc.lines.where((l) {
      final parsedQty = double.tryParse((l.quantity ?? '').replaceAll(',', '.'));
      return l.enteredArticleCode == null ||
          l.enteredArticleCode!.isEmpty ||
          parsedQty == null ||
          parsedQty <= 0;
    });
    if (unlinked.isNotEmpty) {
      _showSnack('Touchez chaque ligne jaune pour choisir son article et sa quantité.');
      return;
    }

    setState(() {
      _busy = true;
      _busyMessage = 'Confirmation…';
    });
    try {
      // Save paper Bon number if user edited it without tapping outside/check.
      final typedPaper = _paperBonCtrl.text.trim();
      var currentDoc = doc;
      if (_paperBonDirty && typedPaper != (doc.paperBonNumber ?? '')) {
        currentDoc = await widget.apiClient.updateHeader(
          documentId: doc.id,
          paperBonNumber: typedPaper,
        );
      }

      final confirmed = currentDoc.status == 'verified'
          ? currentDoc
          : await widget.apiClient.confirmDocument(currentDoc.id);
      if (!mounted) return;

      final batch = widget.activeBatch;
      if (batch != null && batch.status == 'open') {
        try {
          final updatedBatch = await widget.apiClient.addDocumentToBatch(
            batchId: batch.id,
            documentId: confirmed.id,
          );
          final refreshedDoc = await widget.apiClient.getDocument(confirmed.id);
          if (!mounted) return;
          widget.onDocumentUpdated(refreshedDoc);
          widget.onAutoAttachedToBatch?.call(updatedBatch);
          _showSnack('Confirmé et ajouté à ${updatedBatch.batchCode}.');
          return;
        } catch (attachErr) {
          widget.onDocumentUpdated(confirmed);
          _showSnack(
            'Bon confirmé (${formatFriendlyError(attachErr)}).',
          );
          return;
        }
      }

      widget.onDocumentUpdated(confirmed);
      _showSnack('Bon confirmé.');
    } catch (err) {
      _showSnack(formatFriendlyError(err));
    } finally {
      if (mounted) {
        setState(() {
          _busy = false;
          _busyMessage = null;
        });
      }
    }
  }

  void _openFullImage() {
    if (_imageBytes == null) return;
    showDialog<void>(
      context: context,
      builder: (ctx) => Dialog.fullscreen(
        backgroundColor: Colors.black,
        child: Stack(
          children: [
            Center(
              child: InteractiveViewer(
                minScale: 0.7,
                maxScale: 5.0,
                child: Image.memory(_imageBytes!),
              ),
            ),
            Positioned(
              top: 16,
              right: 16,
              child: IconButton.filled(
                style: IconButton.styleFrom(backgroundColor: Colors.white24),
                onPressed: () => Navigator.of(ctx).pop(),
                icon: const Icon(Icons.close, color: Colors.white),
              ),
            ),
          ],
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final doc = widget.document;
    if (doc == null) {
      return Center(
        child: Padding(
          padding: const EdgeInsets.all(28),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              const Icon(
                Icons.fact_check_outlined,
                size: 52,
                color: StockFlowTheme.slateMuted,
              ),
              const SizedBox(height: 14),
              const Text(
                'Aucun Bon sélectionné',
                style: TextStyle(
                  fontSize: 17,
                  fontWeight: FontWeight.w700,
                  color: StockFlowTheme.ink,
                ),
              ),
              const SizedBox(height: 6),
              const Text(
                'Scannez un Bon ou ouvrez-en un depuis Mes Bons.',
                textAlign: TextAlign.center,
                style: TextStyle(fontSize: 13, color: StockFlowTheme.slateMuted),
              ),
              const SizedBox(height: 20),
              Row(
                mainAxisAlignment: MainAxisAlignment.center,
                children: [
                  FilledButton.icon(
                    onPressed: widget.onBackToCapture,
                    icon: const Icon(Icons.camera_alt_outlined, size: 18),
                    label: const Text('Scanner'),
                  ),
                  const SizedBox(width: 10),
                  OutlinedButton(
                    onPressed: widget.onGoToDocuments,
                    child: const Text('Mes Bons'),
                  ),
                ],
              ),
            ],
          ),
        ),
      );
    }

    final validSectionValue =
        _sections.any((s) => s.id == doc.sectionId) ? doc.sectionId : null;
    final canReprocess = _isEditable && doc.status != 'verified';
    final canDelete = const {
      'draft',
      'needs_correction',
      'failed',
      'rejected',
    }.contains(doc.status);

    return Scaffold(
      backgroundColor: StockFlowTheme.slateBg,
      body: Column(
        children: [
          if (_busy)
            const LinearProgressIndicator(
              minHeight: 2.5,
              color: StockFlowTheme.emerald,
            ),
          Expanded(
            child: ListView(
              padding: const EdgeInsets.fromLTRB(16, 12, 16, 24),
              children: [
                if (doc.latestReturnComment != null &&
                    doc.latestReturnComment!.isNotEmpty) ...[
                  _InfoStrip(
                    color: StockFlowTheme.amber,
                    bg: StockFlowTheme.amberSoft,
                    icon: Icons.assignment_return_outlined,
                    title: 'Renvoyé par le Chef',
                    body: doc.latestReturnComment!,
                  ),
                  const SizedBox(height: 12),
                ],
                if (doc.duplicateWarnings.isNotEmpty) ...[
                  _InfoStrip(
                    color: StockFlowTheme.rose,
                    bg: StockFlowTheme.roseSoft,
                    icon: Icons.warning_amber_rounded,
                    title: 'Image possiblement en double',
                    body: doc.duplicateDetails.isNotEmpty
                        ? 'Similaire à ${doc.duplicateDetails.first.existingDocumentNumber}'
                        : doc.duplicateWarnings.first,
                    actionLabel: canDelete ? 'Supprimer' : null,
                    onAction: canDelete ? _deleteCurrentBon : null,
                  ),
                  const SizedBox(height: 12),
                ],
                _PhotoViewerCard(
                  imageBytes: _imageBytes,
                  loading: _loadingImage,
                  hasImage:
                      doc.hasOriginalImage || doc.hasPreprocessedImage || _imageBytes != null,
                  hasPreprocessed: doc.hasPreprocessedImage,
                  imageKind: _imageKind,
                  busy: _busy,
                  canRotate: canReprocess,
                  onTapZoom: _openFullImage,
                  onRotate90: () => _reprocessOcr(rotateDeg: 90),
                  onToggleKind: () {
                    setState(() {
                      _imageKind =
                          _imageKind == 'original' ? 'preprocessed' : 'original';
                    });
                    _loadDocumentImage();
                  },
                ),
                const SizedBox(height: 12),
                Card(
                  child: Padding(
                    padding: const EdgeInsets.all(14),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        Row(
                          children: [
                            Expanded(
                              child: Text(
                                doc.documentNumber,
                                style: const TextStyle(
                                  fontSize: 15,
                                  fontWeight: FontWeight.w700,
                                  color: StockFlowTheme.ink,
                                ),
                              ),
                            ),
                            StockFlowStatusBadge(status: doc.status),
                            if (canReprocess || canDelete)
                              PopupMenuButton<String>(
                                enabled: !_busy,
                                padding: EdgeInsets.zero,
                                icon: const Icon(
                                  Icons.more_vert,
                                  size: 20,
                                  color: StockFlowTheme.slateMuted,
                                ),
                                onSelected: (val) {
                                  if (val == 'reprocess') {
                                    _reprocessOcr();
                                  } else if (val == 'delete') {
                                    _deleteCurrentBon();
                                  }
                                },
                                itemBuilder: (_) => [
                                  if (canReprocess)
                                    const PopupMenuItem(
                                      value: 'reprocess',
                                      child: Text('Relancer la lecture OCR'),
                                    ),
                                  if (canDelete)
                                    const PopupMenuItem(
                                      value: 'delete',
                                      child: Text(
                                        'Supprimer ce Bon',
                                        style: TextStyle(color: StockFlowTheme.rose),
                                      ),
                                    ),
                                ],
                              ),
                          ],
                        ),
                        const SizedBox(height: 12),
                        DropdownButtonFormField<int>(
                          initialValue: validSectionValue,
                          isExpanded: true,
                          decoration: InputDecoration(
                            labelText: 'Section / Département *',
                            enabledBorder: OutlineInputBorder(
                              borderRadius: BorderRadius.circular(12),
                              borderSide: BorderSide(
                                color: validSectionValue == null
                                    ? StockFlowTheme.amber
                                    : StockFlowTheme.slateBorder,
                              ),
                            ),
                          ),
                          items: _sections
                              .map((s) => DropdownMenuItem<int>(
                                    value: s.id,
                                    child: Text('${s.code} · ${s.name}'),
                                  ))
                              .toList(),
                          onChanged: (!_isEditable || _busy)
                              ? null
                              : (val) {
                                  if (val != null) _updateHeader(sectionId: val);
                                },
                        ),
                        const SizedBox(height: 10),
                        Row(
                          children: [
                            Expanded(
                              child: TextField(
                                controller: _paperBonCtrl,
                                enabled: _isEditable && !_busy,
                                onChanged: (_) => setState(() => _paperBonDirty = true),
                                onSubmitted: (val) => _updateHeader(
                                  paperBonNumber: val.trim(),
                                  feedback: 'N° papier enregistré.',
                                ),
                                decoration: InputDecoration(
                                  labelText: 'N° Bon papier',
                                  hintText: 'Ex: 1452',
                                  suffixIcon: _isEditable && _paperBonDirty
                                      ? IconButton(
                                          icon: const Icon(
                                            Icons.check,
                                            size: 18,
                                            color: StockFlowTheme.emerald,
                                          ),
                                          onPressed: _busy
                                              ? null
                                              : () => _updateHeader(
                                                    paperBonNumber:
                                                        _paperBonCtrl.text.trim(),
                                                    feedback: 'N° papier enregistré.',
                                                  ),
                                        )
                                      : null,
                                ),
                              ),
                            ),
                            const SizedBox(width: 10),
                            Expanded(
                              child: InkWell(
                                onTap: (!_isEditable || _busy) ? null : _pickBonDate,
                                borderRadius: BorderRadius.circular(12),
                                child: InputDecorator(
                                  decoration: const InputDecoration(
                                    labelText: 'Date du Bon',
                                    suffixIcon: Icon(
                                      Icons.calendar_today_outlined,
                                      size: 17,
                                    ),
                                  ),
                                  child: Text(
                                    doc.bonDate ?? 'Choisir',
                                    style: TextStyle(
                                      fontSize: 13.5,
                                      color: doc.bonDate != null
                                          ? StockFlowTheme.ink
                                          : StockFlowTheme.slateMuted,
                                    ),
                                  ),
                                ),
                              ),
                            ),
                          ],
                        ),
                        const SizedBox(height: 6),
                        Row(
                          children: [
                            const Expanded(
                              child: Text(
                                'Signature présente sur le Bon',
                                style: TextStyle(
                                  fontSize: 13.5,
                                  color: StockFlowTheme.ink,
                                ),
                              ),
                            ),
                            Switch.adaptive(
                              value: doc.hasSignature ?? false,
                              activeTrackColor: StockFlowTheme.emerald,
                              onChanged: (!_isEditable || _busy)
                                  ? null
                                  : (val) => _updateHeader(hasSignature: val),
                            ),
                          ],
                        ),
                      ],
                    ),
                  ),
                ),
                const SizedBox(height: 16),
                Row(
                  children: [
                    Text(
                      'Articles (${doc.lines.length})',
                      style: const TextStyle(
                        fontSize: 14.5,
                        fontWeight: FontWeight.w700,
                        color: StockFlowTheme.ink,
                      ),
                    ),
                    const Spacer(),
                    if (_isEditable)
                      TextButton.icon(
                        onPressed: _busy ? null : () => _openLineEditor(),
                        icon: const Icon(Icons.add, size: 18),
                        label: const Text('Ajouter'),
                      ),
                  ],
                ),
                const SizedBox(height: 6),
                if (doc.lines.isEmpty)
                  Card(
                    child: Padding(
                      padding: const EdgeInsets.all(18),
                      child: Column(
                        children: [
                          const Text(
                            'Aucun article détecté',
                            style: TextStyle(
                              fontSize: 14,
                              fontWeight: FontWeight.w600,
                              color: StockFlowTheme.ink,
                            ),
                          ),
                          const SizedBox(height: 4),
                          const Text(
                            'Ajoutez les articles manuellement ou relancez l\'OCR.',
                            textAlign: TextAlign.center,
                            style: TextStyle(
                              fontSize: 12.5,
                              color: StockFlowTheme.slateMuted,
                            ),
                          ),
                          const SizedBox(height: 12),
                          if (_isEditable)
                            FilledButton.icon(
                              onPressed: _busy ? null : () => _openLineEditor(),
                              icon: const Icon(Icons.add, size: 18),
                              label: const Text('Ajouter un article'),
                            ),
                        ],
                      ),
                    ),
                  )
                else
                  ...doc.lines.map((line) => _ArticleLineTile(
                        line: line,
                        editable: _isEditable && !_busy,
                        onTap: () => _openLineEditor(existingLine: line),
                        onDelete: () => _deleteLine(line),
                      )),
              ],
            ),
          ),
        ],
      ),
      bottomNavigationBar: _BottomBar(
        doc: doc,
        activeBatch: widget.activeBatch,
        busy: _busy,
        busyMessage: _busyMessage,
        isEditable: _isEditable,
        onConfirm: _confirmDocument,
        onOpenBatchTab: widget.onOpenBatchTab,
      ),
    );
  }
}

class _InfoStrip extends StatelessWidget {
  const _InfoStrip({
    required this.color,
    required this.bg,
    required this.icon,
    required this.title,
    required this.body,
    this.actionLabel,
    this.onAction,
  });

  final Color color;
  final Color bg;
  final IconData icon;
  final String title;
  final String body;
  final String? actionLabel;
  final VoidCallback? onAction;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
      decoration: BoxDecoration(
        color: bg,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: color.withValues(alpha: 0.35)),
      ),
      child: Row(
        children: [
          Icon(icon, color: color, size: 20),
          const SizedBox(width: 10),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  title,
                  style: TextStyle(
                    fontSize: 12.5,
                    fontWeight: FontWeight.w700,
                    color: color,
                  ),
                ),
                Text(
                  body,
                  style: const TextStyle(
                    fontSize: 12.5,
                    color: StockFlowTheme.ink,
                  ),
                ),
              ],
            ),
          ),
          if (actionLabel != null && onAction != null)
            TextButton(
              onPressed: onAction,
              child: Text(actionLabel!, style: TextStyle(color: color)),
            ),
        ],
      ),
    );
  }
}

class _PhotoViewerCard extends StatelessWidget {
  const _PhotoViewerCard({
    required this.imageBytes,
    required this.loading,
    required this.hasImage,
    required this.hasPreprocessed,
    required this.imageKind,
    required this.busy,
    required this.canRotate,
    required this.onTapZoom,
    required this.onRotate90,
    required this.onToggleKind,
  });

  final Uint8List? imageBytes;
  final bool loading;
  final bool hasImage;
  final bool hasPreprocessed;
  final String imageKind;
  final bool busy;
  final bool canRotate;
  final VoidCallback onTapZoom;
  final VoidCallback onRotate90;
  final VoidCallback onToggleKind;

  @override
  Widget build(BuildContext context) {
    if (!hasImage) return const SizedBox.shrink();
    return Container(
      height: 190,
      decoration: BoxDecoration(
        color: const Color(0xFFF1F5F9),
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: StockFlowTheme.slateBorder),
      ),
      clipBehavior: Clip.antiAlias,
      child: Stack(
        fit: StackFit.expand,
        children: [
          if (imageBytes != null)
            GestureDetector(
              onTap: onTapZoom,
              child: Image.memory(imageBytes!, fit: BoxFit.contain),
            )
          else if (loading)
            const Center(
              child: CircularProgressIndicator(
                strokeWidth: 2.2,
                color: StockFlowTheme.emerald,
              ),
            )
          else
            const Center(
              child: Text(
                'Aperçu indisponible',
                style: TextStyle(color: StockFlowTheme.slateMuted, fontSize: 12.5),
              ),
            ),
          Positioned(
            bottom: 8,
            right: 8,
            child: Row(
              children: [
                if (canRotate)
                  _PhotoPillButton(
                    icon: Icons.rotate_right,
                    label: 'Pivoter 90°',
                    onTap: busy ? null : onRotate90,
                  ),
                if (hasPreprocessed) ...[
                  const SizedBox(width: 6),
                  _PhotoPillButton(
                    icon: Icons.auto_fix_high_outlined,
                    label: imageKind == 'original' ? 'Nettoyé' : 'Original',
                    onTap: busy ? null : onToggleKind,
                  ),
                ],
                if (imageBytes != null) ...[
                  const SizedBox(width: 6),
                  _PhotoPillButton(
                    icon: Icons.zoom_in,
                    onTap: onTapZoom,
                  ),
                ],
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class _PhotoPillButton extends StatelessWidget {
  const _PhotoPillButton({
    required this.icon,
    this.label,
    required this.onTap,
  });

  final IconData icon;
  final String? label;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    return Material(
      color: StockFlowTheme.ink.withValues(alpha: 0.78),
      borderRadius: BorderRadius.circular(999),
      child: InkWell(
        onTap: onTap,
        borderRadius: BorderRadius.circular(999),
        child: Padding(
          padding: EdgeInsets.symmetric(
            horizontal: label != null ? 10 : 8,
            vertical: 6,
          ),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              Icon(icon, size: 15, color: Colors.white),
              if (label != null) ...[
                const SizedBox(width: 4),
                Text(
                  label!,
                  style: const TextStyle(
                    color: Colors.white,
                    fontSize: 11.5,
                    fontWeight: FontWeight.w600,
                  ),
                ),
              ],
            ],
          ),
        ),
      ),
    );
  }
}

class _ArticleLineTile extends StatelessWidget {
  const _ArticleLineTile({
    required this.line,
    required this.editable,
    required this.onTap,
    required this.onDelete,
  });

  final DocumentLineModel line;
  final bool editable;
  final VoidCallback onTap;
  final VoidCallback onDelete;

  @override
  Widget build(BuildContext context) {
    final parsedQty =
        double.tryParse((line.quantity ?? '').replaceAll(',', '.'));
    final needsAttention = line.needsReview ||
        line.enteredArticleCode == null ||
        line.enteredArticleCode!.isEmpty ||
        parsedQty == null ||
        parsedQty <= 0;
    final accent =
        needsAttention ? StockFlowTheme.amber : StockFlowTheme.emerald;
    final qtyText =
        line.quantity != null ? '${line.quantity} ${line.unit ?? 'PCS'}' : '?';

    return Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: Material(
        color: StockFlowTheme.slateSurface,
        borderRadius: BorderRadius.circular(12),
        child: InkWell(
          onTap: editable ? onTap : null,
          borderRadius: BorderRadius.circular(12),
          child: Container(
            decoration: BoxDecoration(
              borderRadius: BorderRadius.circular(12),
              border: Border.all(
                color: needsAttention
                    ? StockFlowTheme.amber.withValues(alpha: 0.5)
                    : StockFlowTheme.slateBorder,
              ),
            ),
            child: IntrinsicHeight(
              child: Row(
                children: [
                  Container(
                    width: 4,
                    decoration: BoxDecoration(
                      color: accent,
                      borderRadius: const BorderRadius.horizontal(
                        left: Radius.circular(11),
                      ),
                    ),
                  ),
                  Expanded(
                    child: Padding(
                      padding: const EdgeInsets.symmetric(
                        horizontal: 12,
                        vertical: 11,
                      ),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            line.enteredArticleCode?.isNotEmpty == true
                                ? line.enteredArticleCode!
                                : (line.rawOcrDesignation?.isNotEmpty == true
                                    ? line.rawOcrDesignation!
                                    : 'Article à associer'),
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: const TextStyle(
                              fontSize: 14,
                              fontWeight: FontWeight.w700,
                              color: StockFlowTheme.ink,
                            ),
                          ),
                          const SizedBox(height: 3),
                          Wrap(
                            spacing: 8,
                            runSpacing: 2,
                            children: [
                              if (line.rawOcrDesignation?.isNotEmpty == true &&
                                  line.enteredArticleCode?.isNotEmpty == true)
                                Text(
                                  line.rawOcrDesignation!,
                                  style: const TextStyle(
                                    fontSize: 12,
                                    color: StockFlowTheme.slateMuted,
                                  ),
                                ),
                              Text(
                                'Qté : $qtyText',
                                style: const TextStyle(
                                  fontSize: 12.5,
                                  fontWeight: FontWeight.w700,
                                  color: StockFlowTheme.ink,
                                ),
                              ),
                              if (line.quantityRequested != null)
                                Text(
                                  'Dem : ${line.quantityRequested}',
                                  style: const TextStyle(
                                    fontSize: 12,
                                    color: StockFlowTheme.slateMuted,
                                  ),
                                ),
                              if (line.lotNumber != null &&
                                  line.lotNumber!.isNotEmpty)
                                Text(
                                  'Lot ${line.lotNumber}',
                                  style: const TextStyle(
                                    fontSize: 12,
                                    color: StockFlowTheme.slateMuted,
                                  ),
                                ),
                            ],
                          ),
                          if (needsAttention &&
                              (line.rawOcrDesignation ?? line.rawOcrCode) != null)
                            Padding(
                              padding: const EdgeInsets.only(top: 3),
                              child: Text(
                                'OCR : ${line.rawOcrCode ?? ''} ${line.rawOcrDesignation ?? ''}'
                                    .trim(),
                                maxLines: 1,
                                overflow: TextOverflow.ellipsis,
                                style: const TextStyle(
                                  fontSize: 11.5,
                                  color: StockFlowTheme.amber,
                                ),
                              ),
                            ),
                        ],
                      ),
                    ),
                  ),
                  if (editable)
                    IconButton(
                      icon: const Icon(
                        Icons.close,
                        size: 18,
                        color: StockFlowTheme.slateMuted,
                      ),
                      onPressed: onDelete,
                    ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _BottomBar extends StatelessWidget {
  const _BottomBar({
    required this.doc,
    required this.activeBatch,
    required this.busy,
    required this.busyMessage,
    required this.isEditable,
    required this.onConfirm,
    required this.onOpenBatchTab,
  });

  final DocumentDetailModel doc;
  final BatchSummaryModel? activeBatch;
  final bool busy;
  final String? busyMessage;
  final bool isEditable;
  final VoidCallback onConfirm;
  final VoidCallback? onOpenBatchTab;

  @override
  Widget build(BuildContext context) {
    final batch = activeBatch;
    final canAutoAttach = batch != null && batch.status == 'open';

    return Container(
      padding: const EdgeInsets.fromLTRB(16, 10, 16, 14),
      decoration: const BoxDecoration(
        color: StockFlowTheme.slateSurface,
        border: Border(top: BorderSide(color: StockFlowTheme.slateBorder)),
      ),
      child: SafeArea(
        top: false,
        child: SizedBox(
          width: double.infinity,
          child: isEditable
              ? FilledButton(
                  onPressed: busy ? null : onConfirm,
                  child: Text(
                    busy
                        ? (busyMessage ?? 'Traitement…')
                        : doc.status == 'verified'
                            ? (canAutoAttach
                                ? 'Ajouter au lot ${batch.batchCode}'
                                : 'Bon vérifié')
                            : (canAutoAttach
                                ? 'Confirmer & ajouter au lot'
                                : 'Confirmer le Bon'),
                  ),
                )
              : OutlinedButton(
                  onPressed: onOpenBatchTab,
                  child: const Text('Voir le lot'),
                ),
        ),
      ),
    );
  }
}

class _LineEditorSheet extends StatefulWidget {
  const _LineEditorSheet({
    required this.apiClient,
    required this.documentId,
    required this.existingLine,
    required this.onSaved,
  });

  final StockFlowApiClient apiClient;
  final String documentId;
  final DocumentLineModel? existingLine;
  final void Function(DocumentDetailModel updated) onSaved;

  @override
  State<_LineEditorSheet> createState() => _LineEditorSheetState();
}

class _LineEditorSheetState extends State<_LineEditorSheet> {
  final _searchCtrl = TextEditingController();
  final _qtyCtrl = TextEditingController();
  final _qtyReqCtrl = TextEditingController();
  final _lotCtrl = TextEditingController();
  final _unitCtrl = TextEditingController();

  List<ArticleModel> _suggestions = const [];
  ArticleModel? _selectedArticle;
  bool _searching = false;
  bool _saving = false;
  String? _error;
  Timer? _debounce;

  @override
  void initState() {
    super.initState();
    final existing = widget.existingLine;
    if (existing != null) {
      if (existing.enteredArticleCode != null &&
          existing.enteredArticleCode!.isNotEmpty) {
        _selectedArticle = ArticleModel(
          id: existing.id,
          code: existing.enteredArticleCode!,
          designation: existing.rawOcrDesignation ?? existing.enteredArticleCode!,
          unit: existing.unit ?? 'PCS',
        );
      }
      _searchCtrl.text =
          existing.enteredArticleCode ?? existing.rawOcrDesignation ?? '';
      _qtyCtrl.text =
          existing.quantity != null ? existing.quantity.toString() : '';
      _qtyReqCtrl.text = existing.quantityRequested != null
          ? existing.quantityRequested.toString()
          : '';
      _lotCtrl.text = existing.lotNumber ?? '';
      _unitCtrl.text = existing.unit ?? 'PCS';
    } else {
      _unitCtrl.text = 'PCS';
    }
    _runSearch(_searchCtrl.text);
  }

  @override
  void dispose() {
    _debounce?.cancel();
    _searchCtrl.dispose();
    _qtyCtrl.dispose();
    _qtyReqCtrl.dispose();
    _lotCtrl.dispose();
    _unitCtrl.dispose();
    super.dispose();
  }

  Future<void> _runSearch(String query) async {
    setState(() => _searching = true);
    try {
      final results = await widget.apiClient.searchArticles(query.trim());
      if (!mounted) return;
      setState(() => _suggestions = results);
    } catch (_) {
      // Keep previous suggestions if offline/timeout during typing.
    } finally {
      if (mounted) setState(() => _searching = false);
    }
  }

  void _onSearchChanged(String val) {
    _debounce?.cancel();
    _debounce = Timer(const Duration(milliseconds: 260), () => _runSearch(val));
  }

  Future<void> _save() async {
    final code = _selectedArticle?.code ?? '';
    if (code.isEmpty) {
      setState(() => _error = 'Choisissez un article dans la liste ci-dessous.');
      return;
    }
    final normalizedQty = _qtyCtrl.text.trim().replaceAll(',', '.');
    final qty = double.tryParse(normalizedQty);
    if (qty == null || qty <= 0) {
      setState(() => _error = 'Quantité servie invalide (> 0).');
      return;
    }
    final qtyReqText = _qtyReqCtrl.text.trim().replaceAll(',', '.');
    if (qtyReqText.isNotEmpty) {
      final parsedReq = double.tryParse(qtyReqText);
      if (parsedReq == null || parsedReq < 0) {
        setState(() => _error = 'Quantité demandée invalide.');
        return;
      }
    }

    setState(() {
      _saving = true;
      _error = null;
    });
    try {
      final existing = widget.existingLine;
      final unit =
          _unitCtrl.text.trim().isEmpty ? 'PCS' : _unitCtrl.text.trim();
      final lot = _lotCtrl.text.trim();
      final qtyStr = normalizedQty;
      final qtyReqStr = qtyReqText.isEmpty ? null : qtyReqText;
      final updated = existing != null
          ? await widget.apiClient.correctLine(
              documentId: widget.documentId,
              lineId: existing.id,
              articleCode: code,
              quantity: qtyStr,
              quantityRequested: qtyReqStr,
              lotNumber: lot.isEmpty ? null : lot,
              unit: unit,
            )
          : await widget.apiClient.addLine(
              documentId: widget.documentId,
              articleCode: code,
              quantity: qtyStr,
              quantityRequested: qtyReqStr,
              lotNumber: lot.isEmpty ? null : lot,
              unit: unit,
            );
      if (!mounted) return;
      widget.onSaved(updated);
      Navigator.of(context).pop(true);
    } catch (err) {
      if (!mounted) return;
      setState(() => _error = formatFriendlyError(err));
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final bottomInset = MediaQuery.of(context).viewInsets.bottom;
    return Padding(
      padding: EdgeInsets.fromLTRB(16, 14, 16, bottomInset + 16),
      child: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Row(
              children: [
                Text(
                  widget.existingLine == null
                      ? 'Ajouter un article'
                      : 'Modifier l\'article',
                  style: const TextStyle(
                    fontSize: 16.5,
                    fontWeight: FontWeight.w700,
                    color: StockFlowTheme.ink,
                  ),
                ),
                const Spacer(),
                IconButton(
                  onPressed: () => Navigator.of(context).pop(false),
                  icon: const Icon(Icons.close, size: 20),
                ),
              ],
            ),
            const SizedBox(height: 8),
            TextField(
              controller: _searchCtrl,
              onChanged: _onSearchChanged,
              decoration: InputDecoration(
                labelText: 'Rechercher un article',
                hintText: 'Code Sage ou nom…',
                prefixIcon: const Icon(Icons.search, size: 20),
                suffixIcon: _searching
                    ? const Padding(
                        padding: EdgeInsets.all(12),
                        child: SizedBox(
                          width: 16,
                          height: 16,
                          child: CircularProgressIndicator(strokeWidth: 2),
                        ),
                      )
                    : null,
              ),
            ),
            const SizedBox(height: 8),
            if (_suggestions.isNotEmpty)
              Container(
                constraints: const BoxConstraints(maxHeight: 150),
                decoration: BoxDecoration(
                  borderRadius: BorderRadius.circular(12),
                  border: Border.all(color: StockFlowTheme.slateBorder),
                ),
                child: ListView.separated(
                  shrinkWrap: true,
                  itemCount: _suggestions.length,
                  separatorBuilder: (_, _) => const Divider(height: 1),
                  itemBuilder: (_, idx) {
                    final art = _suggestions[idx];
                    final selected = _selectedArticle?.code == art.code;
                    return ListTile(
                      dense: true,
                      selected: selected,
                      selectedTileColor: StockFlowTheme.emeraldSoft,
                      onTap: () {
                        setState(() {
                          _selectedArticle = art;
                          _unitCtrl.text = art.unit;
                          _searchCtrl.text = art.designation;
                        });
                      },
                      title: Text(
                        art.designation,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(
                          fontSize: 13.5,
                          fontWeight: FontWeight.w600,
                        ),
                      ),
                      trailing: Text(
                        '${art.code} · ${art.unit}',
                        style: const TextStyle(
                          fontSize: 11.5,
                          color: StockFlowTheme.slateMuted,
                        ),
                      ),
                    );
                  },
                ),
              ),
            if (_selectedArticle != null) ...[
              const SizedBox(height: 8),
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
                decoration: BoxDecoration(
                  color: StockFlowTheme.emeraldSoft,
                  borderRadius: BorderRadius.circular(10),
                ),
                child: Text(
                  'Sélectionné : ${_selectedArticle!.code} — ${_selectedArticle!.designation}',
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: const TextStyle(
                    fontSize: 12.5,
                    fontWeight: FontWeight.w600,
                    color: StockFlowTheme.emerald,
                  ),
                ),
              ),
            ],
            const SizedBox(height: 12),
            Row(
              children: [
                Expanded(
                  child: TextField(
                    controller: _qtyCtrl,
                    keyboardType:
                        const TextInputType.numberWithOptions(decimal: true),
                    decoration: const InputDecoration(
                      labelText: 'Qté servie *',
                      hintText: 'Ex: 10',
                    ),
                  ),
                ),
                const SizedBox(width: 10),
                Expanded(
                  child: TextField(
                    controller: _qtyReqCtrl,
                    keyboardType:
                        const TextInputType.numberWithOptions(decimal: true),
                    decoration: const InputDecoration(
                      labelText: 'Qté demandée',
                      hintText: 'Optionnel',
                    ),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 10),
            Row(
              children: [
                Expanded(
                  flex: 2,
                  child: TextField(
                    controller: _lotCtrl,
                    decoration: const InputDecoration(
                      labelText: 'N° de Lot',
                      hintText: 'Optionnel',
                    ),
                  ),
                ),
                const SizedBox(width: 10),
                Expanded(
                  child: TextField(
                    controller: _unitCtrl,
                    decoration: const InputDecoration(labelText: 'Unité'),
                  ),
                ),
              ],
            ),
            if (_error != null) ...[
              const SizedBox(height: 10),
              Text(
                _error!,
                style: const TextStyle(
                  color: StockFlowTheme.rose,
                  fontSize: 12.5,
                  fontWeight: FontWeight.w600,
                ),
              ),
            ],
            const SizedBox(height: 14),
            FilledButton(
              onPressed: _saving ? null : _save,
              child: Text(_saving ? 'Enregistrement…' : 'Enregistrer'),
            ),
          ],
        ),
      ),
    );
  }
}
