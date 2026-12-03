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
    required this.onDocumentUpdated,
    required this.onDocumentConfirmed,
    this.onDocumentDeleted,
    this.onGoToCapture,
    this.activeBatch,
    this.onAutoAttachedToBatch,
  });

  final StockFlowApiClient apiClient;
  final DocumentDetailModel? document;
  final void Function(DocumentDetailModel doc) onDocumentUpdated;
  final void Function(DocumentDetailModel doc) onDocumentConfirmed;
  final void Function(String documentId)? onDocumentDeleted;
  final VoidCallback? onGoToCapture;
  final BatchSummaryModel? activeBatch;
  final void Function(BatchSummaryModel updatedBatch)? onAutoAttachedToBatch;

  @override
  State<VerificationScreen> createState() => _VerificationScreenState();
}

class _VerificationScreenState extends State<VerificationScreen> {
  List<SectionModel> _sections = [];
  bool _sectionsLoading = false;
  bool _busy = false;
  String? _error;

  bool _showImage = true;
  String _imageKind = 'original';
  String? _loadedImageDocId;
  String? _loadedImageKind;
  Uint8List? _imageBytes;
  bool _loadingImage = false;

  late final TextEditingController _paperBonController;

  @override
  void initState() {
    super.initState();
    _paperBonController = TextEditingController(
      text: widget.document?.paperBonNumber ?? '',
    );
    _loadSections();
    _loadDocumentImage();
  }

  @override
  void didUpdateWidget(covariant VerificationScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.document?.id != oldWidget.document?.id) {
      _error = null;
      _paperBonController.text = widget.document?.paperBonNumber ?? '';
      _imageBytes = null;
      _loadedImageDocId = null;
      if (_sections.isEmpty) _loadSections();
      _loadDocumentImage();
    } else if (widget.document?.paperBonNumber !=
            oldWidget.document?.paperBonNumber &&
        _paperBonController.text != (widget.document?.paperBonNumber ?? '')) {
      _paperBonController.text = widget.document?.paperBonNumber ?? '';
    }
  }

  @override
  void dispose() {
    _paperBonController.dispose();
    super.dispose();
  }

  Future<void> _loadSections() async {
    if (_sectionsLoading) return;
    _sectionsLoading = true;
    try {
      final list = await widget.apiClient.listSections();
      if (mounted) setState(() => _sections = list);
    } catch (_) {
      // Handled gracefully with retry button if still empty
    } finally {
      _sectionsLoading = false;
    }
  }

  Future<void> _loadDocumentImage() async {
    final doc = widget.document;
    if (doc == null) return;
    if (!doc.hasOriginalImage && !doc.hasPreprocessedImage) return;
    final kind = (_imageKind == 'preprocessed' && doc.hasPreprocessedImage)
        ? 'preprocessed'
        : 'original';
    if (_loadedImageDocId == doc.id &&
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
      if (mounted && widget.document?.id == doc.id) {
        setState(() => _imageBytes = null);
      }
    } finally {
      if (mounted) setState(() => _loadingImage = false);
    }
  }

  String _normalizeDecimal(String raw) {
    return raw.trim().replaceAll(' ', '').replaceAll(',', '.');
  }

  Future<void> _updateHeader({
    int? sectionId,
    String? paperBonNumber,
    String? bonDate,
    bool? hasSignature,
  }) async {
    final doc = widget.document;
    if (doc == null || _busy) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final updated = await widget.apiClient.updateHeader(
        documentId: doc.id,
        sectionId: sectionId,
        paperBonNumber: paperBonNumber,
        bonDate: bonDate,
        hasSignature: hasSignature,
      );
      if (mounted) widget.onDocumentUpdated(updated);
    } catch (err) {
      if (mounted) setState(() => _error = formatFriendlyError(err));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _pickBonDate() async {
    final doc = widget.document;
    if (doc == null || !doc.isEditable || _busy) return;
    final initial =
        DateTime.tryParse(doc.bonDate ?? '') ?? DateTime.now();
    final picked = await showDatePicker(
      context: context,
      initialDate: initial,
      firstDate: DateTime(2020),
      lastDate: DateTime(2035),
    );
    if (picked == null) return;
    final iso =
        '${picked.year.toString().padLeft(4, '0')}-${picked.month.toString().padLeft(2, '0')}-${picked.day.toString().padLeft(2, '0')}';
    await _updateHeader(bonDate: iso);
  }

  Future<void> _openLineEditor({DocumentLineModel? existingLine}) async {
    final doc = widget.document;
    if (doc == null || !doc.isEditable || _busy) return;
    setState(() {
      _busy = true;
      _error = null;
    });

    List<ArticleModel> initialSuggestions = [];
    try {
      if (existingLine != null) {
        initialSuggestions = await widget.apiClient.matchArticleCandidates(
          code: existingLine.enteredArticleCode ?? existingLine.rawOcrCode,
          designation: existingLine.rawOcrDesignation,
        );
      } else {
        initialSuggestions = await widget.apiClient.searchArticles('');
      }
    } catch (_) {
      initialSuggestions = [];
    } finally {
      if (mounted) setState(() => _busy = false);
    }
    if (!mounted) return;

    final searchCtrl = TextEditingController();
    final codeCtrl = TextEditingController(
      text: existingLine?.enteredArticleCode ?? existingLine?.rawOcrCode ?? '',
    );
    final qtyCtrl = TextEditingController(
      text: existingLine?.quantity ?? existingLine?.rawOcrQty ?? '1',
    );
    final unitCtrl = TextEditingController(text: existingLine?.unit ?? '');
    final lotCtrl = TextEditingController(text: existingLine?.lotNumber ?? '');

    Timer? debounce;
    List<ArticleModel> suggestions = initialSuggestions;
    bool searching = false;
    String? localValidation;

    final saved = await showModalBottomSheet<bool>(
      context: context,
      isScrollControlled: true,
      useSafeArea: true,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(20)),
      ),
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setSheetState) {
          void adjustQty(double delta) {
            final cur =
                double.tryParse(_normalizeDecimal(qtyCtrl.text)) ?? 0.0;
            final next = (cur + delta).clamp(0.5, 999999.0);
            final formatted = next == next.roundToDouble()
                ? next.toInt().toString()
                : next.toStringAsFixed(2);
            setSheetState(() => qtyCtrl.text = formatted);
          }

          return Padding(
            padding: EdgeInsets.only(
              left: 16,
              right: 16,
              top: 16,
              bottom: MediaQuery.of(ctx).viewInsets.bottom + 16,
            ),
            child: SingleChildScrollView(
              child: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Row(
                    children: [
                      Expanded(
                        child: Text(
                          existingLine != null
                              ? 'Modifier ligne #${existingLine.lineIndex}'
                              : 'Ajouter un article',
                          style: Theme.of(ctx).textTheme.titleLarge?.copyWith(
                                fontWeight: FontWeight.w700,
                              ),
                        ),
                      ),
                      IconButton(
                        icon: const Icon(Icons.close),
                        onPressed: () => Navigator.pop(ctx, false),
                      ),
                    ],
                  ),
                  if (existingLine != null) ...[
                    Container(
                      padding: const EdgeInsets.all(10),
                      decoration: BoxDecoration(
                        color: const Color(0xFFF8FAFC),
                        borderRadius: BorderRadius.circular(10),
                        border: Border.all(color: const Color(0xFFE2E8F0)),
                      ),
                      child: Text(
                        'OCR brut : ${existingLine.rawOcrCode ?? "—"} | ${existingLine.rawOcrDesignation ?? "—"} | Qté: ${existingLine.rawOcrQty ?? "—"}'
                        '${existingLine.quantityRequested != null ? " (Demandée: ${existingLine.quantityRequested})" : ""}',
                        style: const TextStyle(
                          fontSize: 12,
                          color: Color(0xFF475569),
                        ),
                      ),
                    ),
                    const SizedBox(height: 10),
                  ],
                  TextField(
                    controller: searchCtrl,
                    decoration: InputDecoration(
                      labelText: 'Rechercher dans le catalogue',
                      hintText: 'Code ou désignation...',
                      prefixIcon: const Icon(Icons.search),
                      suffixIcon: searching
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
                    onChanged: (q) {
                      debounce?.cancel();
                      debounce = Timer(const Duration(milliseconds: 280), () async {
                        setSheetState(() => searching = true);
                        try {
                          final hits = await widget.apiClient.searchArticles(q);
                          if (ctx.mounted) {
                            setSheetState(() => suggestions = hits);
                          }
                        } catch (_) {
                        } finally {
                          if (ctx.mounted) {
                            setSheetState(() => searching = false);
                          }
                        }
                      });
                    },
                  ),
                  const SizedBox(height: 10),
                  if (suggestions.isNotEmpty) ...[
                    const Text(
                      'Suggestions catalogue :',
                      style: TextStyle(fontSize: 12, fontWeight: FontWeight.w700),
                    ),
                    const SizedBox(height: 6),
                    Wrap(
                      spacing: 6,
                      runSpacing: 4,
                      children: suggestions
                          .map(
                            (a) => ActionChip(
                              label: Text(
                                '${a.code} — ${a.designation} (${a.unit})',
                                overflow: TextOverflow.ellipsis,
                              ),
                              onPressed: () {
                                setSheetState(() {
                                  codeCtrl.text = a.code;
                                  unitCtrl.text = a.unit;
                                  localValidation = null;
                                });
                              },
                            ),
                          )
                          .toList(),
                    ),
                    const SizedBox(height: 12),
                  ],
                  TextField(
                    controller: codeCtrl,
                    textCapitalization: TextCapitalization.characters,
                    decoration: const InputDecoration(
                      labelText: 'Code article *',
                    ),
                  ),
                  const SizedBox(height: 10),
                  Row(
                    crossAxisAlignment: CrossAxisAlignment.center,
                    children: [
                      IconButton.outlined(
                        onPressed: () => adjustQty(-1),
                        icon: const Icon(Icons.remove),
                      ),
                      const SizedBox(width: 8),
                      Expanded(
                        child: TextField(
                          controller: qtyCtrl,
                          keyboardType: const TextInputType.numberWithOptions(
                            decimal: true,
                          ),
                          decoration: const InputDecoration(
                            labelText: 'Quantité servie *',
                          ),
                        ),
                      ),
                      const SizedBox(width: 8),
                      IconButton.outlined(
                        onPressed: () => adjustQty(1),
                        icon: const Icon(Icons.add),
                      ),
                    ],
                  ),
                  const SizedBox(height: 10),
                  Row(
                    children: [
                      Expanded(
                        child: TextField(
                          controller: unitCtrl,
                          textCapitalization: TextCapitalization.characters,
                          decoration: const InputDecoration(labelText: 'Unité'),
                        ),
                      ),
                      const SizedBox(width: 10),
                      Expanded(
                        child: TextField(
                          controller: lotCtrl,
                          textCapitalization: TextCapitalization.characters,
                          decoration: const InputDecoration(labelText: 'N° de lot'),
                        ),
                      ),
                    ],
                  ),
                  if (localValidation != null) ...[
                    const SizedBox(height: 8),
                    Text(
                      localValidation!,
                      style: const TextStyle(
                        color: Color(0xFFB91C1C),
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                  ],
                  const SizedBox(height: 16),
                  FilledButton.icon(
                    onPressed: () {
                      final code = codeCtrl.text.trim();
                      final normQty = _normalizeDecimal(qtyCtrl.text);
                      final parsed = double.tryParse(normQty);
                      if (code.isEmpty) {
                        setSheetState(() =>
                            localValidation = 'Le code article est obligatoire.');
                        return;
                      }
                      if (parsed == null || parsed <= 0) {
                        setSheetState(() => localValidation =
                            'Saisissez une quantité positive valide.');
                        return;
                      }
                      Navigator.pop(ctx, true);
                    },
                    icon: const Icon(Icons.save_outlined),
                    label: Text(
                      existingLine != null
                          ? 'Enregistrer ligne'
                          : 'Ajouter au Bon',
                    ),
                  ),
                ],
              ),
            ),
          );
        },
      ),
    );

    debounce?.cancel();
    final chosenCode = codeCtrl.text.trim();
    final chosenQty = _normalizeDecimal(qtyCtrl.text);
    final chosenUnit = unitCtrl.text.trim();
    final chosenLot = lotCtrl.text.trim();

    searchCtrl.dispose();
    codeCtrl.dispose();
    qtyCtrl.dispose();
    unitCtrl.dispose();
    lotCtrl.dispose();

    if (saved != true || !mounted) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final DocumentDetailModel updated;
      if (existingLine != null) {
        updated = await widget.apiClient.correctLine(
          documentId: doc.id,
          lineId: existingLine.id,
          articleCode: chosenCode,
          quantity: chosenQty,
          unit: chosenUnit.isEmpty ? null : chosenUnit,
          lotNumber: chosenLot.isEmpty ? null : chosenLot,
        );
      } else {
        updated = await widget.apiClient.addLine(
          documentId: doc.id,
          articleCode: chosenCode,
          quantity: chosenQty,
          unit: chosenUnit.isEmpty ? null : chosenUnit,
          lotNumber: chosenLot.isEmpty ? null : chosenLot,
        );
      }
      if (mounted) widget.onDocumentUpdated(updated);
    } catch (err) {
      if (mounted) setState(() => _error = formatFriendlyError(err));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _deleteLine(DocumentLineModel line) async {
    final doc = widget.document;
    if (doc == null || !doc.isEditable || _busy) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final updated = await widget.apiClient.deleteLine(
        documentId: doc.id,
        lineId: line.id,
      );
      if (mounted) widget.onDocumentUpdated(updated);
    } catch (err) {
      if (mounted) setState(() => _error = formatFriendlyError(err));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _reprocessOcr() async {
    final doc = widget.document;
    if (doc == null || _busy) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final updated = await widget.apiClient.reprocessOcr(doc.id);
      if (!mounted) return;
      widget.onDocumentUpdated(updated);
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('OCR relancé avec succès.')),
      );
    } catch (err) {
      if (mounted) setState(() => _error = formatFriendlyError(err));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _deleteCurrentBon() async {
    final doc = widget.document;
    if (doc == null || _busy) return;
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Supprimer ce Bon ?'),
        content: Text(
          'Voulez-vous supprimer définitivement ${doc.documentNumber} ?',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx, false),
            child: const Text('Annuler'),
          ),
          FilledButton(
            style: FilledButton.styleFrom(
              backgroundColor: const Color(0xFFDC2626),
            ),
            onPressed: () => Navigator.pop(ctx, true),
            child: const Text('Supprimer'),
          ),
        ],
      ),
    );
    if (ok != true || !mounted) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await widget.apiClient.deleteDocument(doc.id);
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('Bon ${doc.documentNumber} supprimé.')),
      );
      widget.onDocumentDeleted?.call(doc.id);
    } catch (err) {
      if (mounted) setState(() => _error = formatFriendlyError(err));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _confirmDocument() async {
    final doc = widget.document;
    if (doc == null || _busy) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final confirmed = await widget.apiClient.confirmDocument(doc.id);
      if (!mounted) return;

      // Optionally attach immediately to active open batch in turbo workflow!
      final activeBatch = widget.activeBatch;
      if (activeBatch != null && activeBatch.status == 'open') {
        try {
          final updatedBatch = await widget.apiClient.addDocumentToBatch(
            batchId: activeBatch.id,
            documentId: confirmed.id,
          );
          if (!mounted) return;
          widget.onAutoAttachedToBatch?.call(updatedBatch);
          final refreshedDoc = await widget.apiClient.getDocument(confirmed.id);
          if (!mounted) return;
          ScaffoldMessenger.of(context).showSnackBar(
            SnackBar(
              content: Text(
                'Bon ${confirmed.documentNumber} confirmé et ajouté à ${updatedBatch.batchCode}.',
              ),
            ),
          );
          widget.onDocumentConfirmed(refreshedDoc);
          return;
        } catch (_) {
          // Fall through to standard verified navigation if batch attach fails
        }
      }

      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('Bon ${confirmed.documentNumber} confirmé !')),
      );
      widget.onDocumentConfirmed(confirmed);
    } catch (err) {
      if (mounted) setState(() => _error = formatFriendlyError(err));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  void _openFullscreenImage() {
    if (_imageBytes == null) return;
    showDialog<void>(
      context: context,
      builder: (ctx) => Dialog.fullscreen(
        child: Scaffold(
          backgroundColor: Colors.black,
          appBar: AppBar(
            backgroundColor: Colors.black,
            title: Text(widget.document?.documentNumber ?? 'Photo du Bon'),
            leading: IconButton(
              icon: const Icon(Icons.close),
              onPressed: () => Navigator.pop(ctx),
            ),
          ),
          body: InteractiveViewer(
            minScale: 0.8,
            maxScale: 5.0,
            child: Center(
              child: Image.memory(_imageBytes!, fit: BoxFit.contain),
            ),
          ),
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
          padding: const EdgeInsets.all(24),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              const Icon(
                Icons.fact_check_outlined,
                size: 56,
                color: Color(0xFF94A3B8),
              ),
              const SizedBox(height: 12),
              const Text(
                'Capturez un Bon de sortie pour vérifier les lignes extraites.',
                textAlign: TextAlign.center,
                style: TextStyle(fontSize: 16, fontWeight: FontWeight.w600),
              ),
              if (widget.onGoToCapture != null) ...[
                const SizedBox(height: 14),
                FilledButton.icon(
                  onPressed: widget.onGoToCapture,
                  icon: const Icon(Icons.camera_alt_outlined),
                  label: const Text('Aller au Scanner'),
                ),
              ],
            ],
          ),
        ),
      );
    }

    final reviewRemaining = doc.lines.where((l) => l.needsReview).length;
    final safeSectionValue =
        _sections.any((s) => s.id == doc.sectionId) ? doc.sectionId : null;
    final hasAnyImage =
        doc.hasOriginalImage || doc.hasPreprocessedImage || _imageBytes != null;

    return Column(
      children: [
        Expanded(
          child: ListView(
            padding: const EdgeInsets.all(14),
            children: [
              if (hasAnyImage)
                Card(
                  child: Column(
                    children: [
                      ListTile(
                        dense: true,
                        leading: const Icon(Icons.image_outlined),
                        title: const Text(
                          'Photo du Bon papier',
                          style: TextStyle(fontWeight: FontWeight.w700),
                        ),
                        trailing: Wrap(
                          spacing: 4,
                          children: [
                            if (doc.hasPreprocessedImage)
                              ChoiceChip(
                                label: const Text('Nettoyée'),
                                selected: _imageKind == 'preprocessed',
                                onSelected: (sel) {
                                  if (!sel) return;
                                  setState(() => _imageKind = 'preprocessed');
                                  _loadDocumentImage();
                                },
                              ),
                            if (doc.hasOriginalImage)
                              ChoiceChip(
                                label: const Text('Originale'),
                                selected: _imageKind == 'original',
                                onSelected: (sel) {
                                  if (!sel) return;
                                  setState(() => _imageKind = 'original');
                                  _loadDocumentImage();
                                },
                              ),
                            IconButton(
                              tooltip: 'Plein écran',
                              icon: const Icon(Icons.fullscreen),
                              onPressed:
                                  _imageBytes != null ? _openFullscreenImage : null,
                            ),
                            IconButton(
                              tooltip: _showImage ? 'Masquer' : 'Afficher',
                              icon: Icon(
                                _showImage
                                    ? Icons.expand_less
                                    : Icons.expand_more,
                              ),
                              onPressed: () =>
                                  setState(() => _showImage = !_showImage),
                            ),
                          ],
                        ),
                      ),
                      if (_showImage)
                        SizedBox(
                          height: 190,
                          width: double.infinity,
                          child: _loadingImage
                              ? const Center(child: CircularProgressIndicator())
                              : _imageBytes != null
                                  ? InteractiveViewer(
                                      minScale: 1.0,
                                      maxScale: 4.0,
                                      child: Image.memory(
                                        _imageBytes!,
                                        fit: BoxFit.contain,
                                      ),
                                    )
                                  : const Center(
                                      child: Text('Aperçu indisponible'),
                                    ),
                        ),
                    ],
                  ),
                ),

              if (doc.latestReturnComment != null)
                Container(
                  margin: const EdgeInsets.symmetric(vertical: 5),
                  padding: const EdgeInsets.all(12),
                  decoration: BoxDecoration(
                    color: const Color(0xFFFEF2F2),
                    borderRadius: BorderRadius.circular(12),
                    border: Border.all(color: const Color(0xFFFCA5A5)),
                  ),
                  child: Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      const Icon(Icons.feedback_outlined,
                          color: Color(0xFFB91C1C)),
                      const SizedBox(width: 10),
                      Expanded(
                        child: Text(
                          'Motif du Chef : ${doc.latestReturnComment}',
                          style: const TextStyle(
                            color: Color(0xFF991B1B),
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                      ),
                    ],
                  ),
                ),

              if (doc.duplicateWarnings.isNotEmpty)
                Container(
                  margin: const EdgeInsets.symmetric(vertical: 5),
                  padding: const EdgeInsets.all(12),
                  decoration: BoxDecoration(
                    color: const Color(0xFFFEF3C7),
                    borderRadius: BorderRadius.circular(12),
                    border: Border.all(color: const Color(0xFFFCD34D)),
                  ),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      ...doc.duplicateWarnings.map(
                        (w) => Text(
                          'Alerte doublon : $w',
                          style: const TextStyle(
                            color: Color(0xFF92400E),
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                      ),
                      if (doc.isEditable) ...[
                        const SizedBox(height: 6),
                        OutlinedButton.icon(
                          onPressed: _busy ? null : _deleteCurrentBon,
                          icon: const Icon(Icons.delete_outline,
                              color: Color(0xFFB91C1C)),
                          label: const Text('Supprimer ce doublon'),
                        ),
                      ],
                    ],
                  ),
                ),

              Card(
                child: Padding(
                  padding: const EdgeInsets.all(14),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Row(
                        children: [
                          Expanded(
                            child: Text(
                              doc.documentNumber,
                              style: Theme.of(context)
                                  .textTheme
                                  .titleMedium
                                  ?.copyWith(fontWeight: FontWeight.w700),
                            ),
                          ),
                          StockFlowStatusBadge(status: doc.status),
                        ],
                      ),
                      const SizedBox(height: 12),
                      DropdownButtonFormField<int>(
                        key: ValueKey('sec_${doc.id}_${_sections.length}'),
                        initialValue: safeSectionValue,
                        decoration: InputDecoration(
                          labelText: 'Section / Département *',
                          suffixIcon: _sections.isEmpty
                              ? IconButton(
                                  icon: const Icon(Icons.refresh),
                                  onPressed: _loadSections,
                                )
                              : null,
                        ),
                        items: _sections
                            .map(
                              (s) => DropdownMenuItem<int>(
                                value: s.id,
                                child: Text('${s.code} — ${s.name}'),
                              ),
                            )
                            .toList(),
                        onChanged: (_busy || !doc.isEditable)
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
                              controller: _paperBonController,
                              enabled: !_busy && doc.isEditable,
                              decoration: InputDecoration(
                                labelText: 'N° Bon papier',
                                suffixIcon: doc.isEditable
                                    ? IconButton(
                                        tooltip: 'Enregistrer N° papier',
                                        icon: const Icon(Icons.check),
                                        onPressed: _busy
                                            ? null
                                            : () => _updateHeader(
                                                  paperBonNumber:
                                                      _paperBonController.text,
                                                ),
                                      )
                                    : null,
                              ),
                              onSubmitted: (val) =>
                                  _updateHeader(paperBonNumber: val),
                            ),
                          ),
                          const SizedBox(width: 10),
                          Expanded(
                            child: OutlinedButton.icon(
                              onPressed: (_busy || !doc.isEditable)
                                  ? null
                                  : _pickBonDate,
                              icon: const Icon(Icons.calendar_today, size: 17),
                              label: Text(doc.bonDate ?? 'Date Bon'),
                            ),
                          ),
                        ],
                      ),
                      const SizedBox(height: 6),
                      SwitchListTile.adaptive(
                        contentPadding: EdgeInsets.zero,
                        title: const Text('Signature présente sur le Bon'),
                        value: doc.hasSignature ?? false,
                        onChanged: (_busy || !doc.isEditable)
                            ? null
                            : (val) => _updateHeader(hasSignature: val),
                      ),
                    ],
                  ),
                ),
              ),

              if (_error != null)
                Container(
                  margin: const EdgeInsets.symmetric(vertical: 6),
                  padding: const EdgeInsets.all(12),
                  decoration: BoxDecoration(
                    color: const Color(0xFFFEF2F2),
                    borderRadius: BorderRadius.circular(10),
                    border: Border.all(color: const Color(0xFFFCA5A5)),
                  ),
                  child: Text(
                    _error!,
                    style: TextStyle(
                      color: Theme.of(context).colorScheme.error,
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                ),

              Padding(
                padding: const EdgeInsets.symmetric(vertical: 8),
                child: Row(
                  children: [
                    Expanded(
                      child: Text(
                        'Articles (${doc.lines.length})'
                        '${reviewRemaining > 0 ? " • $reviewRemaining à vérifier" : ""}',
                        style: const TextStyle(fontWeight: FontWeight.w700),
                      ),
                    ),
                    if (doc.isEditable && doc.status != 'verified')
                      TextButton.icon(
                        onPressed: _busy ? null : _reprocessOcr,
                        icon: const Icon(Icons.refresh, size: 18),
                        label: const Text('Relancer OCR'),
                      ),
                    if (doc.isEditable)
                      TextButton.icon(
                        onPressed: _busy ? null : () => _openLineEditor(),
                        icon: const Icon(Icons.add_circle_outline, size: 18),
                        label: const Text('Ajouter'),
                      ),
                  ],
                ),
              ),

              if (doc.lines.isEmpty)
                Card(
                  child: Padding(
                    padding: const EdgeInsets.all(18),
                    child: Column(
                      children: [
                        const Text(
                          'Aucune ligne détectée automatiquement.',
                          style: TextStyle(fontWeight: FontWeight.w600),
                        ),
                        const SizedBox(height: 8),
                        if (doc.isEditable)
                          FilledButton.icon(
                            onPressed: _busy ? null : () => _openLineEditor(),
                            icon: const Icon(Icons.add),
                            label: const Text('Ajouter un article manuellement'),
                          ),
                      ],
                    ),
                  ),
                ),

              ...doc.lines.map(
                (line) => Card(
                  color: line.needsReview
                      ? const Color(0xFFFFFBEB)
                      : const Color(0xFFF0FDF4),
                  shape: RoundedRectangleBorder(
                    borderRadius: BorderRadius.circular(14),
                    side: BorderSide(
                      color: line.needsReview
                          ? const Color(0xFFF59E0B)
                          : const Color(0xFF86EFAC),
                      width: 1.4,
                    ),
                  ),
                  child: ListTile(
                    contentPadding:
                        const EdgeInsets.symmetric(horizontal: 14, vertical: 6),
                    onTap: (_busy || !doc.isEditable)
                        ? null
                        : () => _openLineEditor(existingLine: line),
                    leading: CircleAvatar(
                      backgroundColor: line.needsReview
                          ? const Color(0xFFFEF3C7)
                          : const Color(0xFFDCFCE7),
                      child: Text(
                        '#${line.lineIndex}',
                        style: TextStyle(
                          fontWeight: FontWeight.w700,
                          color: line.needsReview
                              ? const Color(0xFFB45309)
                              : const Color(0xFF15803D),
                        ),
                      ),
                    ),
                    title: Text(
                      line.enteredArticleCode ??
                          line.rawOcrCode ??
                          'Article inconnu',
                      style: const TextStyle(
                        fontWeight: FontWeight.w700,
                        fontFamily: 'monospace',
                        fontSize: 16,
                      ),
                    ),
                    subtitle: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        const SizedBox(height: 2),
                        Text(
                          'Qté servie: ${line.quantity ?? "?"} ${line.unit ?? ""}'
                          '${line.quantityRequested != null ? " (Demandée: ${line.quantityRequested})" : ""}',
                          style: const TextStyle(fontWeight: FontWeight.w600),
                        ),
                        if (line.lotNumber != null &&
                            line.lotNumber!.isNotEmpty)
                          Text(
                            'Lot: ${line.lotNumber}',
                            style: const TextStyle(fontSize: 12),
                          ),
                        Text(
                          'OCR: ${line.rawOcrCode ?? "—"} • ${line.rawOcrDesignation ?? ""}'
                          '${line.ocrConfidence != null ? " (${(line.ocrConfidence! * 100).round()}%)" : ""}',
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: const TextStyle(
                            fontSize: 12,
                            color: Color(0xFF64748B),
                          ),
                        ),
                      ],
                    ),
                    trailing: doc.isEditable
                        ? Row(
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              Icon(
                                line.needsReview
                                    ? Icons.warning_amber_rounded
                                    : Icons.edit_outlined,
                                color: line.needsReview
                                    ? const Color(0xFFD97706)
                                    : const Color(0xFF475569),
                              ),
                              IconButton(
                                tooltip: 'Supprimer ligne',
                                icon: const Icon(Icons.delete_outline,
                                    color: Color(0xFFDC2626)),
                                onPressed:
                                    _busy ? null : () => _deleteLine(line),
                              ),
                            ],
                          )
                        : null,
                  ),
                ),
              ),
              if (doc.isEditable && doc.status != 'verified') ...[
                const SizedBox(height: 8),
                OutlinedButton.icon(
                  onPressed: _busy ? null : _deleteCurrentBon,
                  icon: const Icon(Icons.delete_outline, color: Color(0xFFDC2626)),
                  label: const Text('Supprimer ce Bon'),
                ),
              ],
            ],
          ),
        ),

        if (doc.isEditable)
          SafeArea(
            top: false,
            child: Container(
              padding: const EdgeInsets.fromLTRB(14, 10, 14, 12),
              decoration: const BoxDecoration(
                color: Colors.white,
                border: Border(top: BorderSide(color: Color(0xFFE2E8F0))),
              ),
              child: FilledButton.icon(
                key: const Key('confirm_bon_button'),
                onPressed: _busy ? null : _confirmDocument,
                icon: _busy
                    ? const SizedBox(
                        width: 18,
                        height: 18,
                        child: CircularProgressIndicator(
                          strokeWidth: 2,
                          color: Colors.white,
                        ),
                      )
                    : const Icon(Icons.check_circle_outline),
                label: Text(
                  widget.activeBatch != null &&
                          widget.activeBatch!.status == 'open'
                      ? 'Confirmer & ajouter au lot ${widget.activeBatch!.batchCode}'
                      : 'Confirmer ce Bon',
                ),
                style: FilledButton.styleFrom(
                  minimumSize: const Size.fromHeight(54),
                ),
              ),
            ),
          ),
      ],
    );
  }
}
