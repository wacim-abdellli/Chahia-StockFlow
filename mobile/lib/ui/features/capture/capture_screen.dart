import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:image_picker/image_picker.dart';

import '../../../data/models/stockflow_models.dart';
import '../../../data/repositories/stockflow_repository.dart';
import '../../core/theme.dart';

class CaptureScreen extends StatefulWidget {
  const CaptureScreen({
    super.key,
    required this.repository,
    required this.onDocumentReadyForReview,
    this.activeBatch,
    this.onQueueChanged,
  });

  final StockFlowRepository repository;
  final void Function(DocumentDetailModel doc) onDocumentReadyForReview;
  final BatchSummaryModel? activeBatch;
  final void Function(int failedCount)? onQueueChanged;

  @override
  State<CaptureScreen> createState() => _CaptureScreenState();
}

class _CaptureScreenState extends State<CaptureScreen> {
  final ImagePicker _picker = ImagePicker();
  Uint8List? _previewBytes;
  String? _previewName;
  bool _uploading = false;
  String? _statusMessage;
  bool _isErrorBanner = false;
  List<QueuedBonItem> _queue = [];

  @override
  void initState() {
    super.initState();
    _loadQueue();
    if (!kIsWeb) {
      _recoverLostCameraPhoto();
    }
  }

  Future<void> _recoverLostCameraPhoto() async {
    try {
      final response = await _picker.retrieveLostData();
      if (response.isEmpty || response.file == null) return;
      final bytes = await response.file!.readAsBytes();
      if (!mounted) return;
      setState(() {
        _previewBytes = bytes;
        _previewName = response.file!.name;
        _statusMessage = 'Photo récupérée automatiquement — prête à analyser.';
        _isErrorBanner = false;
      });
    } catch (_) {
      // Ignored on platforms not supporting lost data retrieval
    }
  }

  Future<void> _loadQueue() async {
    final items = await widget.repository.queueService.listQueue();
    if (!mounted) return;
    setState(() => _queue = items);
    final failedCount = items.where((e) => e.status != 'uploaded').length;
    widget.onQueueChanged?.call(failedCount);
  }

  Future<void> _pickImage(ImageSource source) async {
    try {
      final picked = await _picker.pickImage(
        source: source,
        imageQuality: 84,
        maxWidth: 1600,
        maxHeight: 1600,
      );
      if (picked == null) return;
      final bytes = await picked.readAsBytes();
      if (!mounted) return;
      setState(() {
        _previewBytes = bytes;
        _previewName = picked.name;
        _statusMessage = null;
        _isErrorBanner = false;
      });
    } catch (err) {
      if (!mounted) return;
      setState(() {
        _statusMessage = 'Impossible d’accéder à l’image : ${formatFriendlyError(err)}';
        _isErrorBanner = true;
      });
    }
  }

  Future<void> _submitCapture() async {
    if (_previewBytes == null || _uploading) return;
    final bytes = _previewBytes!;
    final filename = _previewName ?? 'bon.jpg';

    setState(() {
      _uploading = true;
      _statusMessage = 'Envoi et extraction OCR en cours…';
      _isErrorBanner = false;
    });
    try {
      final (queued, doc) = await widget.repository.captureAndUploadOrQueue(
        imageBytes: bytes,
        filename: filename,
      );
      await _loadQueue();
      if (!mounted) return;
      if (doc != null) {
        setState(() {
          _previewBytes = null;
          _previewName = null;
          _statusMessage = 'Bon ${doc.documentNumber} analysé par OCR.';
          _isErrorBanner = false;
        });
        widget.onDocumentReadyForReview(doc);
      } else {
        // Clear preview so re-tapping cannot enqueue a duplicate copy
        setState(() {
          _previewBytes = null;
          _previewName = null;
          _statusMessage =
              'Sauvegardé en file hors-ligne : ${formatFriendlyError(queued.lastError ?? "Erreur réseau")}';
          _isErrorBanner = true;
        });
      }
    } catch (err) {
      if (mounted) {
        setState(() {
          _statusMessage = formatFriendlyError(err);
          _isErrorBanner = true;
        });
      }
    } finally {
      if (mounted) setState(() => _uploading = false);
    }
  }

  Future<void> _retryItem(QueuedBonItem item) async {
    if (_uploading) return;
    setState(() => _uploading = true);
    try {
      final doc = await widget.repository.retryQueuedItem(item);
      await _loadQueue();
      if (!mounted) return;
      if (doc != null) {
        setState(() {
          _statusMessage = 'Bon ${doc.documentNumber} synchronisé.';
          _isErrorBanner = false;
        });
        widget.onDocumentReadyForReview(doc);
      } else {
        setState(() {
          _statusMessage = 'Échec de synchronisation — réessayez plus tard.';
          _isErrorBanner = true;
        });
      }
    } catch (err) {
      if (mounted) {
        setState(() {
          _statusMessage = formatFriendlyError(err);
          _isErrorBanner = true;
        });
      }
    } finally {
      if (mounted) setState(() => _uploading = false);
    }
  }

  Future<void> _retryAllPending() async {
    final pending = _queue.where((i) => i.status != 'uploaded').toList();
    if (pending.isEmpty || _uploading) return;
    setState(() => _uploading = true);
    int synced = 0;
    try {
      for (final item in pending) {
        final doc = await widget.repository.retryQueuedItem(item);
        if (doc != null) synced++;
      }
      await _loadQueue();
      if (!mounted) return;
      setState(() {
        _statusMessage = '$synced / ${pending.length} Bon(s) synchronisé(s).';
        _isErrorBanner = synced == 0;
      });
    } finally {
      if (mounted) setState(() => _uploading = false);
    }
  }

  Future<void> _deleteQueuedItem(QueuedBonItem item) async {
    await widget.repository.queueService.removeUploaded(item.idempotencyKey);
    await _loadQueue();
  }

  Future<void> _openUploadedItem(QueuedBonItem item) async {
    if (item.uploadedDocumentId == null || _uploading) return;
    setState(() => _uploading = true);
    try {
      final doc = await widget.repository.apiClient.getDocument(item.uploadedDocumentId!);
      if (!mounted) return;
      widget.onDocumentReadyForReview(doc);
    } catch (err) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(formatFriendlyError(err))),
      );
    } finally {
      if (mounted) setState(() => _uploading = false);
    }
  }

  String _formatTime(String iso) {
    final dt = DateTime.tryParse(iso)?.toLocal();
    if (dt == null) return '';
    String two(int n) => n.toString().padLeft(2, '0');
    return '${two(dt.day)}/${two(dt.month)} ${two(dt.hour)}:${two(dt.minute)}';
  }

  @override
  Widget build(BuildContext context) {
    final pendingItems = _queue.where((i) => i.status != 'uploaded').toList();
    final batch = widget.activeBatch;

    return RefreshIndicator(
      onRefresh: _loadQueue,
      child: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          if (batch != null)
            Container(
              margin: const EdgeInsets.only(bottom: 12),
              padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
              decoration: BoxDecoration(
                color: const Color(0xFFEFF6FF),
                borderRadius: BorderRadius.circular(12),
                border: Border.all(color: const Color(0xFF93C5FD)),
              ),
              child: Row(
                children: [
                  const Icon(Icons.layers, color: Color(0xFF1D4ED8), size: 20),
                  const SizedBox(width: 10),
                  Expanded(
                    child: Text(
                      'Lot actif : ${batch.batchCode} (${batch.totalDocuments}/${batch.targetCount} Bons)',
                      style: const TextStyle(
                        fontWeight: FontWeight.w700,
                        color: Color(0xFF1E3A8A),
                      ),
                    ),
                  ),
                ],
              ),
            ),
          FilledButton.icon(
            onPressed: _uploading ? null : () => _pickImage(ImageSource.camera),
            icon: const Icon(Icons.camera_alt_rounded, size: 24),
            label: const Text('Prendre photo Bon'),
            style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(58)),
          ),
          const SizedBox(height: 10),
          OutlinedButton.icon(
            onPressed: _uploading ? null : () => _pickImage(ImageSource.gallery),
            icon: const Icon(Icons.photo_library_outlined),
            label: const Text('Galerie'),
            style: OutlinedButton.styleFrom(minimumSize: const Size.fromHeight(50)),
          ),
          const SizedBox(height: 10),
          const Text(
            'Conseil : posez le Bon à plat sous un bon éclairage et cadrez toute la feuille.',
            style: TextStyle(fontSize: 12, color: Color(0xFF64748B)),
            textAlign: TextAlign.center,
          ),
          if (_statusMessage != null) ...[
            const SizedBox(height: 12),
            Container(
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(
                color: _isErrorBanner
                    ? const Color(0xFFFEF2F2)
                    : const Color(0xFFECFDF5),
                borderRadius: BorderRadius.circular(12),
                border: Border.all(
                  color: _isErrorBanner
                      ? const Color(0xFFFCA5A5)
                      : const Color(0xFF6EE7B7),
                ),
              ),
              child: Row(
                children: [
                  Icon(
                    _isErrorBanner
                        ? Icons.warning_amber_rounded
                        : Icons.check_circle_outline,
                    color: _isErrorBanner
                        ? const Color(0xFFB91C1C)
                        : const Color(0xFF047857),
                  ),
                  const SizedBox(width: 10),
                  Expanded(
                    child: Text(
                      _statusMessage!,
                      style: TextStyle(
                        fontWeight: FontWeight.w600,
                        color: _isErrorBanner
                            ? const Color(0xFF991B1B)
                            : const Color(0xFF065F46),
                      ),
                    ),
                  ),
                ],
              ),
            ),
          ],
          if (_previewBytes != null) ...[
            const SizedBox(height: 12),
            Card(
              child: Padding(
                padding: const EdgeInsets.all(12),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Row(
                      mainAxisAlignment: MainAxisAlignment.spaceBetween,
                      children: [
                        const Text(
                          'Aperçu avant OCR',
                          style: TextStyle(fontWeight: FontWeight.w700),
                        ),
                        TextButton.icon(
                          onPressed: _uploading
                              ? null
                              : () => setState(() {
                                    _previewBytes = null;
                                    _previewName = null;
                                  }),
                          icon: const Icon(Icons.close, size: 18),
                          label: const Text('Annuler'),
                        ),
                      ],
                    ),
                    ClipRRect(
                      borderRadius: BorderRadius.circular(10),
                      child: Container(
                        color: const Color(0xFFF8FAFC),
                        height: 260,
                        child: Image.memory(_previewBytes!, fit: BoxFit.contain),
                      ),
                    ),
                    if (_uploading) ...[
                      const SizedBox(height: 10),
                      const LinearProgressIndicator(),
                    ],
                    const SizedBox(height: 10),
                    FilledButton.icon(
                      onPressed: _uploading ? null : _submitCapture,
                      icon: const Icon(Icons.document_scanner_outlined),
                      label: Text(
                        _uploading ? 'Analyse OCR en cours...' : 'Envoyer pour OCR',
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ],
          const SizedBox(height: 20),
          Row(
            children: [
              Expanded(
                child: Text(
                  'File d\'attente locale (${_queue.length})',
                  style: Theme.of(context).textTheme.titleMedium?.copyWith(
                        fontWeight: FontWeight.w700,
                      ),
                ),
              ),
              if (pendingItems.isNotEmpty)
                TextButton.icon(
                  onPressed: _uploading ? null : _retryAllPending,
                  icon: const Icon(Icons.sync, size: 18),
                  label: Text('Tout renvoyer (${pendingItems.length})'),
                ),
            ],
          ),
          const SizedBox(height: 6),
          if (_queue.isEmpty)
            const Card(
              child: Padding(
                padding: EdgeInsets.all(18),
                child: Column(
                  children: [
                    Icon(Icons.cloud_done_outlined, size: 32, color: Color(0xFF94A3B8)),
                    SizedBox(height: 6),
                    Text(
                      'Aucun Bon en attente hors-ligne.',
                      style: TextStyle(color: Color(0xFF64748B)),
                    ),
                  ],
                ),
              ),
            )
          else
            ..._queue.map(
              (item) => Card(
                child: ListTile(
                  onTap: item.status == 'uploaded' && item.uploadedDocumentId != null
                      ? () => _openUploadedItem(item)
                      : (item.status != 'uploaded' ? () => _retryItem(item) : null),
                  leading: item.imageBase64.isNotEmpty
                      ? ClipRRect(
                          borderRadius: BorderRadius.circular(8),
                          child: Image.memory(
                            base64Decode(item.imageBase64),
                            width: 48,
                            height: 48,
                            fit: BoxFit.cover,
                            errorBuilder: (_, _, _) => const Icon(Icons.receipt_long),
                          ),
                        )
                      : const CircleAvatar(
                          backgroundColor: Color(0xFFDCFCE7),
                          child: Icon(Icons.check, color: Color(0xFF15803D)),
                        ),
                  title: Row(
                    children: [
                      StockFlowStatusBadge(status: item.status),
                      const SizedBox(width: 8),
                      Expanded(
                        child: Text(
                          _formatTime(item.createdAtIso),
                          style: const TextStyle(fontSize: 12, color: Color(0xFF64748B)),
                          overflow: TextOverflow.ellipsis,
                        ),
                      ),
                    ],
                  ),
                  subtitle: item.lastError != null
                      ? Padding(
                          padding: const EdgeInsets.only(top: 4),
                          child: Text(
                            formatFriendlyError(item.lastError!),
                            maxLines: 2,
                            overflow: TextOverflow.ellipsis,
                            style: const TextStyle(fontSize: 12, color: Color(0xFFB91C1C)),
                          ),
                        )
                      : (item.status == 'uploaded'
                          ? const Padding(
                              padding: EdgeInsets.only(top: 4),
                              child: Text('Appuyez pour ouvrir', style: TextStyle(fontSize: 12)),
                            )
                          : null),
                  trailing: Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      if (item.status != 'uploaded')
                        IconButton(
                          tooltip: 'Réessayer',
                          icon: const Icon(Icons.refresh, color: Color(0xFF1D4ED8)),
                          onPressed: _uploading ? null : () => _retryItem(item),
                        ),
                      IconButton(
                        tooltip: 'Supprimer',
                        icon: const Icon(Icons.delete_outline, color: Color(0xFF64748B)),
                        onPressed: _uploading ? null : () => _deleteQueuedItem(item),
                      ),
                    ],
                  ),
                ),
              ),
            ),
        ],
      ),
    );
  }
}
