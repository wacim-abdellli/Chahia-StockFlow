import 'dart:async';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:image_picker/image_picker.dart';

import '../../../data/models/stockflow_models.dart';
import '../../../data/repositories/stockflow_repository.dart';
import '../../core/theme.dart';

class CaptureScreen extends StatefulWidget {
  const CaptureScreen({
    super.key,
    required this.repository,
    required this.activeBatch,
    required this.onDocumentUploaded,
    required this.onNavigateToBatches,
    this.onQueueChanged,
  });

  final StockFlowRepository repository;
  final BatchSummaryModel? activeBatch;
  final void Function(DocumentDetailModel document, [Uint8List? localBytes])
      onDocumentUploaded;
  final VoidCallback onNavigateToBatches;
  final void Function(int failedCount)? onQueueChanged;

  @override
  State<CaptureScreen> createState() => _CaptureScreenState();
}

class _CaptureScreenState extends State<CaptureScreen> {
  final ImagePicker _picker = ImagePicker();
  Uint8List? _selectedBytes;
  String _selectedName = 'bon.jpg';
  int _quarterTurns = 0;

  bool _uploading = false;
  bool _uploadingManual = false;
  int _elapsedSeconds = 0;
  Timer? _elapsedTimer;

  List<QueuedBonItem> _queue = const [];
  int? _lastReportedFailedCount;

  @override
  void initState() {
    super.initState();
    _recoverLostCameraPhoto();
    _loadQueue();
  }

  @override
  void dispose() {
    _elapsedTimer?.cancel();
    super.dispose();
  }

  Future<void> _recoverLostCameraPhoto() async {
    try {
      final lost = await _picker.retrieveLostData();
      if (lost.isEmpty || lost.file == null) return;
      final bytes = await lost.file!.readAsBytes();
      if (!mounted) return;
      setState(() {
        _selectedBytes = bytes;
        _selectedName = lost.file!.name;
        _quarterTurns = 0;
      });
    } catch (_) {
      // Ignored on platforms where retrieveLostData is unsupported.
    }
  }

  Future<void> _loadQueue() async {
    final items = await widget.repository.queueService.listQueue();
    if (!mounted) return;
    setState(() => _queue = items);
    final failedCount = items.where((q) => q.status != 'uploaded').length;
    if (failedCount != _lastReportedFailedCount) {
      _lastReportedFailedCount = failedCount;
      widget.onQueueChanged?.call(failedCount);
    }
  }

  Future<void> _pickImage(ImageSource source) async {
    try {
      final picked = await _picker.pickImage(
        source: source,
        maxWidth: 1400,
        maxHeight: 1400,
        imageQuality: 85,
      );
      if (picked == null) return;
      final bytes = await picked.readAsBytes();
      if (!mounted) return;
      setState(() {
        _selectedBytes = bytes;
        _selectedName = picked.name;
        _quarterTurns = 0;
      });
    } catch (err) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('Impossible d\'ouvrir l\'image : $err')),
      );
    }
  }

  void _startElapsedClock() {
    _elapsedTimer?.cancel();
    _elapsedSeconds = 0;
    _elapsedTimer = Timer.periodic(const Duration(seconds: 1), (_) {
      if (!mounted) return;
      setState(() => _elapsedSeconds++);
    });
  }

  void _stopElapsedClock() {
    _elapsedTimer?.cancel();
    _elapsedTimer = null;
  }

  Future<void> _submitCapture({bool runOcr = true}) async {
    final bytes = _selectedBytes;
    if (bytes == null || _uploading) return;

    final rotateDeg = (_quarterTurns * 90) % 360;
    setState(() {
      _uploading = true;
      _uploadingManual = !runOcr;
    });
    if (runOcr) _startElapsedClock();

    try {
      final (queued, doc) = await widget.repository.captureAndUploadOrQueue(
        imageBytes: bytes,
        filename: _selectedName,
        runOcr: runOcr,
        rotateDeg: rotateDeg,
      );
      await _loadQueue();
      if (!mounted) return;

      if (doc != null) {
        final previewForVerify = rotateDeg == 0 ? bytes : null;
        setState(() {
          _selectedBytes = null;
          _quarterTurns = 0;
        });
        widget.onDocumentUploaded(doc, previewForVerify);
      } else {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(
              queued.lastError != null
                  ? formatFriendlyError(queued.lastError!)
                  : 'Photo enregistrée hors-ligne pour réessayer.',
            ),
          ),
        );
      }
    } finally {
      _stopElapsedClock();
      if (mounted) {
        setState(() {
          _uploading = false;
          _uploadingManual = false;
        });
      }
    }
  }

  Future<void> _retryItem(QueuedBonItem item) async {
    setState(() => _uploading = true);
    _startElapsedClock();
    try {
      final doc = await widget.repository.retryQueuedItem(item);
      await _loadQueue();
      if (!mounted) return;
      if (doc != null) {
        widget.onDocumentUploaded(doc);
      } else {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(
            content: Text('Nouvel échec — vérifiez le serveur.'),
          ),
        );
      }
    } finally {
      _stopElapsedClock();
      if (mounted) setState(() => _uploading = false);
    }
  }

  Future<void> _retryAllPending() async {
    final pending = _queue.where((q) => q.status != 'uploaded').toList();
    if (pending.isEmpty || _uploading) return;
    setState(() => _uploading = true);
    _startElapsedClock();
    var ok = 0;
    DocumentDetailModel? lastDoc;
    try {
      for (final item in pending) {
        final doc = await widget.repository.retryQueuedItem(item);
        if (doc != null) {
          ok++;
          lastDoc = doc;
        }
      }
      await _loadQueue();
      if (!mounted) return;
      if (ok == 1 && pending.length == 1 && lastDoc != null) {
        widget.onDocumentUploaded(lastDoc);
        return;
      }
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('$ok / ${pending.length} Bon(s) envoyés.')),
      );
    } finally {
      _stopElapsedClock();
      if (mounted) setState(() => _uploading = false);
    }
  }

  Future<void> _deleteQueuedItem(QueuedBonItem item) async {
    await widget.repository.queueService.removeUploaded(item.idempotencyKey);
    await _loadQueue();
  }

  Future<void> _openUploadedItem(QueuedBonItem item) async {
    if (item.uploadedDocumentId == null) return;
    setState(() => _uploading = true);
    try {
      final doc =
          await widget.repository.apiClient.getDocument(item.uploadedDocumentId!);
      if (!mounted) return;
      widget.onDocumentUploaded(doc);
    } catch (err) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(formatFriendlyError(err))),
      );
    } finally {
      if (mounted) setState(() => _uploading = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final pendingItems = _queue.where((q) => q.status != 'uploaded').toList();

    return ListView(
      padding: const EdgeInsets.fromLTRB(16, 14, 16, 28),
      children: [
        _ActiveBatchBar(
          batch: widget.activeBatch,
          onTap: widget.onNavigateToBatches,
        ),
        const SizedBox(height: 14),
        if (_selectedBytes == null)
          _EmptyCaptureCard(
            busy: _uploading,
            onCamera: () => _pickImage(ImageSource.camera),
            onGallery: () => _pickImage(ImageSource.gallery),
          )
        else
          _PreviewCaptureCard(
            bytes: _selectedBytes!,
            quarterTurns: _quarterTurns,
            uploading: _uploading,
            uploadingManual: _uploadingManual,
            elapsedSeconds: _elapsedSeconds,
            onRotate: () => setState(() => _quarterTurns = (_quarterTurns + 1) % 4),
            onClear: () => setState(() {
              _selectedBytes = null;
              _quarterTurns = 0;
            }),
            onAnalyzeOcr: () => _submitCapture(runOcr: true),
            onQuickManual: () => _submitCapture(runOcr: false),
          ),
        if (_queue.isNotEmpty) ...[
          const SizedBox(height: 20),
          Row(
            children: [
              Text(
                'En attente (${pendingItems.length})',
                style: const TextStyle(
                  fontSize: 13.5,
                  fontWeight: FontWeight.w700,
                  color: StockFlowTheme.ink,
                ),
              ),
              const Spacer(),
              if (pendingItems.isNotEmpty)
                TextButton(
                  onPressed: _uploading ? null : _retryAllPending,
                  child: const Text('Tout envoyer'),
                ),
            ],
          ),
          const SizedBox(height: 6),
          ..._queue.take(5).map((item) => _QueueItemTile(
                item: item,
                busy: _uploading,
                onTap: () => item.status == 'uploaded'
                    ? _openUploadedItem(item)
                    : _retryItem(item),
                onDelete: () => _deleteQueuedItem(item),
              )),
        ],
      ],
    );
  }
}

class _ActiveBatchBar extends StatelessWidget {
  const _ActiveBatchBar({required this.batch, required this.onTap});

  final BatchSummaryModel? batch;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final active = batch;
    return Material(
      color: StockFlowTheme.slateSurface,
      borderRadius: BorderRadius.circular(12),
      child: InkWell(
        onTap: onTap,
        borderRadius: BorderRadius.circular(12),
        child: Container(
          padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 11),
          decoration: BoxDecoration(
            borderRadius: BorderRadius.circular(12),
            border: Border.all(
              color: active != null
                  ? StockFlowTheme.emerald.withValues(alpha: 0.4)
                  : StockFlowTheme.slateBorder,
            ),
          ),
          child: Row(
            children: [
              Icon(
                active != null ? Icons.inventory_2 : Icons.inventory_2_outlined,
                size: 19,
                color: active != null
                    ? StockFlowTheme.emerald
                    : StockFlowTheme.slateMuted,
              ),
              const SizedBox(width: 10),
              Expanded(
                child: active != null
                    ? Text(
                        '${active.title} · ${active.totalDocuments}/${active.targetCount} Bons',
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(
                          fontSize: 13.5,
                          fontWeight: FontWeight.w600,
                          color: StockFlowTheme.ink,
                        ),
                      )
                    : const Text(
                        'Aucun lot actif — toucher pour en choisir un',
                        style: TextStyle(
                          fontSize: 13,
                          color: StockFlowTheme.slateMuted,
                        ),
                      ),
              ),
              const SizedBox(width: 6),
              Text(
                active != null ? 'Changer' : 'Lots',
                style: const TextStyle(
                  fontSize: 12.5,
                  fontWeight: FontWeight.w600,
                  color: StockFlowTheme.emerald,
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _EmptyCaptureCard extends StatelessWidget {
  const _EmptyCaptureCard({
    required this.busy,
    required this.onCamera,
    required this.onGallery,
  });

  final bool busy;
  final VoidCallback onCamera;
  final VoidCallback onGallery;

  @override
  Widget build(BuildContext context) {
    return Card(
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 28),
        child: Column(
          children: [
            Container(
              width: 64,
              height: 64,
              decoration: BoxDecoration(
                color: StockFlowTheme.emeraldSoft,
                borderRadius: BorderRadius.circular(18),
              ),
              child: const Icon(
                Icons.document_scanner_outlined,
                color: StockFlowTheme.emerald,
                size: 32,
              ),
            ),
            const SizedBox(height: 16),
            const Text(
              'Scanner un Bon de sortie',
              style: TextStyle(
                fontSize: 18,
                fontWeight: FontWeight.w700,
                color: StockFlowTheme.ink,
              ),
            ),
            const SizedBox(height: 6),
            const Text(
              'Placez la feuille bien à plat et dans le bon sens.',
              textAlign: TextAlign.center,
              style: TextStyle(
                fontSize: 13,
                color: StockFlowTheme.slateMuted,
              ),
            ),
            const SizedBox(height: 22),
            SizedBox(
              width: double.infinity,
              child: FilledButton.icon(
                onPressed: busy ? null : onCamera,
                icon: const Icon(Icons.camera_alt_outlined, size: 20),
                label: const Text('Prendre une photo'),
              ),
            ),
            const SizedBox(height: 10),
            SizedBox(
              width: double.infinity,
              child: OutlinedButton.icon(
                onPressed: busy ? null : onGallery,
                icon: const Icon(Icons.photo_library_outlined, size: 19),
                label: const Text('Choisir depuis la galerie'),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _PreviewCaptureCard extends StatelessWidget {
  const _PreviewCaptureCard({
    required this.bytes,
    required this.quarterTurns,
    required this.uploading,
    required this.uploadingManual,
    required this.elapsedSeconds,
    required this.onRotate,
    required this.onClear,
    required this.onAnalyzeOcr,
    required this.onQuickManual,
  });

  final Uint8List bytes;
  final int quarterTurns;
  final bool uploading;
  final bool uploadingManual;
  final int elapsedSeconds;
  final VoidCallback onRotate;
  final VoidCallback onClear;
  final VoidCallback onAnalyzeOcr;
  final VoidCallback onQuickManual;

  @override
  Widget build(BuildContext context) {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            ClipRRect(
              borderRadius: BorderRadius.circular(10),
              child: Container(
                height: 280,
                color: const Color(0xFFF1F5F9),
                child: Stack(
                  fit: StackFit.expand,
                  children: [
                    Center(
                      child: RotatedBox(
                        quarterTurns: quarterTurns,
                        child: Image.memory(bytes, fit: BoxFit.contain),
                      ),
                    ),
                    if (!uploading)
                      Positioned(
                        top: 8,
                        right: 8,
                        child: Row(
                          children: [
                            _OverlayActionChip(
                              icon: Icons.rotate_right,
                              label: 'Pivoter',
                              onTap: onRotate,
                            ),
                            const SizedBox(width: 6),
                            _OverlayActionChip(
                              icon: Icons.close,
                              onTap: onClear,
                            ),
                          ],
                        ),
                      ),
                  ],
                ),
              ),
            ),
            const SizedBox(height: 14),
            if (uploading)
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 14),
                decoration: BoxDecoration(
                  color: StockFlowTheme.emeraldSoft,
                  borderRadius: BorderRadius.circular(12),
                ),
                child: Row(
                  children: [
                    const SizedBox(
                      width: 20,
                      height: 20,
                      child: CircularProgressIndicator(
                        strokeWidth: 2.3,
                        color: StockFlowTheme.emerald,
                      ),
                    ),
                    const SizedBox(width: 12),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            uploadingManual
                                ? 'Envoi rapide…'
                                : 'Lecture du Bon en cours (${elapsedSeconds}s)',
                            style: const TextStyle(
                              fontWeight: FontWeight.w700,
                              fontSize: 13.5,
                              color: StockFlowTheme.ink,
                            ),
                          ),
                          const SizedBox(height: 2),
                          Text(
                            uploadingManual
                                ? 'Ouverture sur Vérifier…'
                                : 'Détection du texte et des quantités…',
                            style: const TextStyle(
                              fontSize: 12,
                              color: StockFlowTheme.slateMuted,
                            ),
                          ),
                        ],
                      ),
                    ),
                  ],
                ),
              )
            else ...[
              FilledButton.icon(
                onPressed: onAnalyzeOcr,
                icon: const Icon(Icons.auto_awesome_outlined, size: 19),
                label: const Text('Analyser le Bon (OCR)'),
              ),
              const SizedBox(height: 6),
              TextButton(
                onPressed: onQuickManual,
                child: const Text('Saisie directe sans OCR (instantané)'),
              ),
            ],
          ],
        ),
      ),
    );
  }
}

class _OverlayActionChip extends StatelessWidget {
  const _OverlayActionChip({
    required this.icon,
    this.label,
    required this.onTap,
  });

  final IconData icon;
  final String? label;
  final VoidCallback onTap;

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
            horizontal: label != null ? 10 : 7,
            vertical: 6,
          ),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              Icon(icon, size: 16, color: Colors.white),
              if (label != null) ...[
                const SizedBox(width: 4),
                Text(
                  label!,
                  style: const TextStyle(
                    color: Colors.white,
                    fontSize: 12,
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

class _QueueItemTile extends StatelessWidget {
  const _QueueItemTile({
    required this.item,
    required this.busy,
    required this.onTap,
    required this.onDelete,
  });

  final QueuedBonItem item;
  final bool busy;
  final VoidCallback onTap;
  final VoidCallback onDelete;

  @override
  Widget build(BuildContext context) {
    final isDone = item.status == 'uploaded';
    return Container(
      margin: const EdgeInsets.only(bottom: 8),
      decoration: BoxDecoration(
        color: StockFlowTheme.slateSurface,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: StockFlowTheme.slateBorder),
      ),
      child: ListTile(
        dense: true,
        onTap: busy ? null : onTap,
        leading: Icon(
          isDone ? Icons.check_circle_outline : Icons.cloud_off_outlined,
          color: isDone ? StockFlowTheme.emerald : StockFlowTheme.amber,
        ),
        title: Text(
          item.filename,
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
          style: const TextStyle(fontSize: 13.5, fontWeight: FontWeight.w600),
        ),
        subtitle: Text(
          isDone ? 'Envoyé — toucher pour ouvrir' : 'Échec d\'envoi — réessayer',
          style: const TextStyle(fontSize: 12, color: StockFlowTheme.slateMuted),
        ),
        trailing: IconButton(
          icon: const Icon(Icons.close, size: 18),
          onPressed: busy ? null : onDelete,
        ),
      ),
    );
  }
}
