import 'package:flutter/material.dart';

import '../../../data/models/stockflow_models.dart';
import '../../../data/services/stockflow_api_client.dart';

class BatchesScreen extends StatefulWidget {
  const BatchesScreen({
    super.key,
    required this.apiClient,
    this.verifiedDocument,
  });

  final StockFlowApiClient apiClient;
  final DocumentDetailModel? verifiedDocument;

  @override
  State<BatchesScreen> createState() => _BatchesScreenState();
}

class _BatchesScreenState extends State<BatchesScreen> {
  List<BatchSummaryModel> _batches = [];
  bool _busy = false;
  String? _feedback;

  @override
  void initState() {
    super.initState();
    _loadBatches();
  }

  Future<void> _loadBatches() async {
    try {
      final list = await widget.apiClient.listBatches();
      if (mounted) setState(() => _batches = list);
    } catch (err) {
      if (mounted) setState(() => _feedback = err.toString());
    }
  }

  Future<void> _createBatch() async {
    setState(() => _busy = true);
    try {
      await widget.apiClient.createBatch('Lot Magasinier');
      await _loadBatches();
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _addVerifiedDoc(BatchSummaryModel batch) async {
    final doc = widget.verifiedDocument;
    if (doc == null) return;
    setState(() {
      _busy = true;
      _feedback = null;
    });
    try {
      final updated = await widget.apiClient.addDocumentToBatch(
        batchId: batch.id,
        documentId: doc.id,
      );
      if (mounted) {
        setState(() {
          _feedback =
              'Bon ${doc.documentNumber} ajouté à ${updated.batchCode} (${updated.totalDocuments} Bons).';
        });
      }
      await _loadBatches();
    } catch (err) {
      if (mounted) setState(() => _feedback = err.toString());
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _submitBatch(BatchSummaryModel batch) async {
    setState(() {
      _busy = true;
      _feedback = null;
    });
    try {
      await widget.apiClient.submitBatch(batch.id);
      if (mounted) {
        setState(() => _feedback = 'Lot ${batch.batchCode} transmis au Chef.');
      }
      await _loadBatches();
    } catch (err) {
      if (mounted) setState(() => _feedback = err.toString());
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final verifiedDoc = widget.verifiedDocument;
    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        Row(
          mainAxisAlignment: MainAxisAlignment.spaceBetween,
          children: [
            Text('Lots partagés (30–50 Bons)',
                style: Theme.of(context).textTheme.titleMedium),
            FilledButton.icon(
              onPressed: _busy ? null : _createBatch,
              icon: const Icon(Icons.add),
              label: const Text('Nouveau Lot'),
            ),
          ],
        ),
        if (_feedback != null) ...[
          const SizedBox(height: 10),
          Card(
            color: Colors.blue.shade50,
            child: Padding(
              padding: const EdgeInsets.all(12),
              child: Text(_feedback!),
            ),
          ),
        ],
        const SizedBox(height: 10),
        ..._batches.map(
          (batch) => Card(
            child: Padding(
              padding: const EdgeInsets.all(12),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    '${batch.batchCode} — ${batch.status}',
                    style: const TextStyle(fontWeight: FontWeight.bold),
                  ),
                  Text(batch.title),
                  const SizedBox(height: 8),
                  Wrap(
                    spacing: 8,
                    children: [
                      if (batch.status == 'open' &&
                          verifiedDoc != null &&
                          verifiedDoc.status == 'verified')
                        FilledButton(
                          onPressed: _busy ? null : () => _addVerifiedDoc(batch),
                          child: Text('Ajouter ${verifiedDoc.documentNumber}'),
                        ),
                      if (batch.status == 'open')
                        OutlinedButton(
                          onPressed: _busy ? null : () => _submitBatch(batch),
                          child: const Text('Soumettre au Chef'),
                        ),
                    ],
                  ),
                ],
              ),
            ),
          ),
        ),
      ],
    );
  }
}
