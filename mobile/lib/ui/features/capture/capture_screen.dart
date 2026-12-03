import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:image_picker/image_picker.dart';

import '../../../data/models/stockflow_models.dart';
import '../../../data/repositories/stockflow_repository.dart';

class CaptureScreen extends StatefulWidget {
  const CaptureScreen({
    super.key,
    required this.repository,
    required this.onDocumentReadyForReview,
  });

  final StockFlowRepository repository;
  final void Function(DocumentDetailModel doc) onDocumentReadyForReview;

  @override
  State<CaptureScreen> createState() => _CaptureScreenState();
}

class _CaptureScreenState extends State<CaptureScreen> {
  final ImagePicker _picker = ImagePicker();
  Uint8List? _previewBytes;
  String? _previewName;
  bool _uploading = false;
  List<QueuedBonItem> _queue = [];
  String? _statusMessage;

  @override
  void initState() {
    super.initState();
    _loadQueue();
  }

  Future<void> _loadQueue() async {
    final items = await widget.repository.queueService.listQueue();
    if (mounted) setState(() => _queue = items);
  }

  Future<void> _pickImage(ImageSource source) async {
    final picked = await _picker.pickImage(source: source, imageQuality: 90);
    if (picked == null) return;
    final bytes = await picked.readAsBytes();
    if (!mounted) return;
    setState(() {
      _previewBytes = bytes;
      _previewName = picked.name;
      _statusMessage = null;
    });
  }

  Future<void> _submitCapture() async {
    if (_previewBytes == null) return;
    setState(() {
      _uploading = true;
      _statusMessage = null;
    });
    final (queued, doc) = await widget.repository.captureAndUploadOrQueue(
      imageBytes: _previewBytes!,
      filename: _previewName ?? 'bon.jpg',
    );
    await _loadQueue();
    if (!mounted) return;
    setState(() => _uploading = false);
    if (doc != null) {
      setState(() {
        _previewBytes = null;
        _statusMessage = 'Bon ${doc.documentNumber} analysé par OCR.';
      });
      widget.onDocumentReadyForReview(doc);
    } else {
      setState(() {
        _statusMessage =
            'Mis en file hors-ligne (${queued.status}): ${queued.lastError ?? ""}';
      });
    }
  }

  Future<void> _retryItem(QueuedBonItem item) async {
    setState(() => _uploading = true);
    final doc = await widget.repository.retryQueuedItem(item);
    await _loadQueue();
    if (!mounted) return;
    setState(() => _uploading = false);
    if (doc != null) {
      widget.onDocumentReadyForReview(doc);
    }
  }

  @override
  Widget build(BuildContext context) {
    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        Wrap(
          spacing: 12,
          runSpacing: 8,
          children: [
            FilledButton.icon(
              onPressed: _uploading ? null : () => _pickImage(ImageSource.camera),
              icon: const Icon(Icons.camera_alt),
              label: const Text('Prendre photo Bon'),
            ),
            OutlinedButton.icon(
              onPressed: _uploading ? null : () => _pickImage(ImageSource.gallery),
              icon: const Icon(Icons.photo_library),
              label: const Text('Galerie'),
            ),
          ],
        ),
        if (_statusMessage != null) ...[
          const SizedBox(height: 12),
          Card(
            color: Colors.blue.shade50,
            child: Padding(
              padding: const EdgeInsets.all(12),
              child: Text(_statusMessage!),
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
                  SizedBox(
                    height: 260,
                    child: Image.memory(_previewBytes!, fit: BoxFit.contain),
                  ),
                  const SizedBox(height: 10),
                  FilledButton.icon(
                    onPressed: _uploading ? null : _submitCapture,
                    icon: const Icon(Icons.cloud_upload),
                    label: Text(
                      _uploading ? 'Envoi et OCR...' : 'Envoyer pour OCR',
                    ),
                  ),
                ],
              ),
            ),
          ),
        ],
        const SizedBox(height: 18),
        Text(
          'File d\'attente locale (${_queue.length})',
          style: Theme.of(context).textTheme.titleMedium,
        ),
        const SizedBox(height: 8),
        if (_queue.isEmpty)
          const Text('Aucun Bon en attente hors-ligne.')
        else
          ..._queue.map(
            (item) => Card(
              child: ListTile(
                title: Text(item.filename),
                subtitle: Text('Statut: ${item.status} ${item.lastError ?? ""}'),
                trailing: item.status == 'failed'
                    ? IconButton(
                        icon: const Icon(Icons.refresh),
                        onPressed: _uploading ? null : () => _retryItem(item),
                      )
                    : Icon(
                        item.status == 'uploaded'
                            ? Icons.check_circle
                            : Icons.schedule,
                        color: item.status == 'uploaded'
                            ? Colors.green
                            : Colors.orange,
                      ),
              ),
            ),
          ),
      ],
    );
  }
}
