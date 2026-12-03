import 'package:flutter/material.dart';

import '../../../data/models/stockflow_models.dart';
import '../../../data/services/stockflow_api_client.dart';
import '../../core/theme.dart';

class BatchesScreen extends StatefulWidget {
  const BatchesScreen({
    super.key,
    required this.apiClient,
    this.verifiedDocument,
    this.activeBatchId,
    this.onActiveBatchChanged,
    this.onDocumentUpdated,
    this.refreshTrigger = 0,
  });

  final StockFlowApiClient apiClient;
  final DocumentDetailModel? verifiedDocument;
  final String? activeBatchId;
  final void Function(BatchSummaryModel? batch)? onActiveBatchChanged;
  final void Function(DocumentDetailModel doc)? onDocumentUpdated;
  final int refreshTrigger;

  @override
  State<BatchesScreen> createState() => _BatchesScreenState();
}

class _BatchesScreenState extends State<BatchesScreen> {
  List<BatchSummaryModel> _batches = [];
  bool _loading = false;
  bool _busy = false;
  String? _feedback;
  bool _isError = false;

  @override
  void initState() {
    super.initState();
    _loadBatches();
  }

  @override
  void didUpdateWidget(covariant BatchesScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.refreshTrigger != oldWidget.refreshTrigger) {
      _loadBatches();
    }
  }

  Future<void> _loadBatches() async {
    setState(() => _loading = true);
    try {
      final list = await widget.apiClient.listBatches();
      if (!mounted) return;
      setState(() => _batches = list);
      if (widget.activeBatchId != null) {
        final found = list.where((b) => b.id == widget.activeBatchId).firstOrNull;
        widget.onActiveBatchChanged?.call(found);
      }
    } catch (err) {
      if (mounted) {
        setState(() {
          _feedback = formatFriendlyError(err);
          _isError = true;
        });
      }
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _createBatch() async {
    final result = await showDialog<({String title, int target})>(
      context: context,
      builder: (ctx) => const _CreateBatchDialog(),
    );
    if (result == null || !mounted) return;

    setState(() {
      _busy = true;
      _feedback = null;
      _isError = false;
    });
    try {
      final created = await widget.apiClient.createBatch(
        result.title,
        targetCount: result.target,
      );
      if (!mounted) return;
      widget.onActiveBatchChanged?.call(created);
      await _loadBatches();
      if (mounted) {
        setState(() {
          _feedback = 'Lot ${created.batchCode} créé et défini comme lot actif.';
          _isError = false;
        });
      }
    } catch (err) {
      if (mounted) {
        setState(() {
          _feedback = formatFriendlyError(err);
          _isError = true;
        });
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _addVerifiedDoc(BatchSummaryModel batch) async {
    final doc = widget.verifiedDocument;
    if (doc == null || _busy) return;
    setState(() {
      _busy = true;
      _feedback = null;
      _isError = false;
    });
    try {
      final updated = await widget.apiClient.addDocumentToBatch(
        batchId: batch.id,
        documentId: doc.id,
      );
      final refreshedDoc = await widget.apiClient.getDocument(doc.id);
      if (!mounted) return;
      widget.onDocumentUpdated?.call(refreshedDoc);
      setState(() {
        _feedback =
            'Bon ${doc.documentNumber} ajouté à ${updated.batchCode} (${updated.totalDocuments} Bons).';
        _isError = false;
      });
      await _loadBatches();
    } catch (err) {
      if (mounted) {
        setState(() {
          _feedback = formatFriendlyError(err);
          _isError = true;
        });
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _submitBatch(BatchSummaryModel batch) async {
    if (batch.totalDocuments == 0) {
      setState(() {
        _feedback = 'Impossible de soumettre un lot vide.';
        _isError = true;
      });
      return;
    }
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Soumettre au Chef ?'),
        content: Text(
          'Verrouiller le lot ${batch.batchCode} (${batch.totalDocuments} Bons) et l’envoyer pour validation ?',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx, false),
            child: const Text('Annuler'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(ctx, true),
            child: const Text('Soumettre'),
          ),
        ],
      ),
    );
    if (ok != true || !mounted) return;

    setState(() {
      _busy = true;
      _feedback = null;
      _isError = false;
    });
    try {
      await widget.apiClient.submitBatch(batch.id);
      if (!mounted) return;
      if (widget.activeBatchId == batch.id) {
        widget.onActiveBatchChanged?.call(null);
      }
      setState(() {
        _feedback = 'Lot ${batch.batchCode} transmis au Chef.';
        _isError = false;
      });
      await _loadBatches();
    } catch (err) {
      if (mounted) {
        setState(() {
          _feedback = formatFriendlyError(err);
          _isError = true;
        });
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _openBatchDetail(BatchSummaryModel batch) async {
    try {
      final detail = await widget.apiClient.getBatchDetail(batch.id);
      if (!mounted) return;
      await showModalBottomSheet<void>(
        context: context,
        isScrollControlled: true,
        useSafeArea: true,
        shape: const RoundedRectangleBorder(
          borderRadius: BorderRadius.vertical(top: Radius.circular(20)),
        ),
        builder: (ctx) => StatefulBuilder(
          builder: (ctx, setSheetState) => DraggableScrollableSheet(
            expand: false,
            initialChildSize: 0.65,
            minChildSize: 0.4,
            maxChildSize: 0.9,
            builder: (_, scrollCtrl) => ListView(
              controller: scrollCtrl,
              padding: const EdgeInsets.all(16),
              children: [
                Row(
                  children: [
                    Expanded(
                      child: Text(
                        detail.batch.batchCode,
                        style: Theme.of(ctx).textTheme.titleLarge?.copyWith(
                              fontWeight: FontWeight.w700,
                            ),
                      ),
                    ),
                    StockFlowStatusBadge(status: detail.batch.status),
                  ],
                ),
                const SizedBox(height: 6),
                Text(
                  '${detail.batch.title} • Contributeurs : ${detail.contributors.isEmpty ? "—" : detail.contributors.join(", ")}',
                  style: const TextStyle(color: Color(0xFF64748B)),
                ),
                const SizedBox(height: 12),
                if (detail.duplicateWarnings.isNotEmpty)
                  Container(
                    margin: const EdgeInsets.only(bottom: 10),
                    padding: const EdgeInsets.all(10),
                    decoration: BoxDecoration(
                      color: const Color(0xFFFEF3C7),
                      borderRadius: BorderRadius.circular(10),
                    ),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: detail.duplicateWarnings
                          .map((w) => Text(w, style: const TextStyle(fontWeight: FontWeight.w600)))
                          .toList(),
                    ),
                  ),
                ...detail.documents.map(
                  (d) => Card(
                    child: ListTile(
                      title: Text(d.documentNumber),
                      subtitle: Text('${d.lineCount} ligne(s)'),
                      trailing: Row(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          StockFlowStatusBadge(status: d.status),
                          if (detail.batch.status == 'open')
                            IconButton(
                              tooltip: 'Retirer du lot',
                              icon: const Icon(Icons.remove_circle_outline,
                                  color: Color(0xFFDC2626)),
                              onPressed: () async {
                                try {
                                  await widget.apiClient.removeDocumentFromBatch(
                                    batchId: detail.batch.id,
                                    documentId: d.id,
                                  );
                                  if (ctx.mounted) Navigator.pop(ctx);
                                  await _loadBatches();
                                } catch (e) {
                                  if (mounted) {
                                    ScaffoldMessenger.of(context).showSnackBar(
                                      SnackBar(content: Text(formatFriendlyError(e))),
                                    );
                                  }
                                }
                              },
                            ),
                        ],
                      ),
                    ),
                  ),
                ),
              ],
            ),
          ),
        ),
      );
    } catch (err) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text(formatFriendlyError(err))),
        );
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final verifiedDoc = widget.verifiedDocument;
    return RefreshIndicator(
      onRefresh: _loadBatches,
      child: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Row(
            children: [
              Expanded(
                child: Text(
                  'Lots partagés (30–50 Bons)',
                  style: Theme.of(context).textTheme.titleMedium?.copyWith(
                        fontWeight: FontWeight.w700,
                      ),
                ),
              ),
              const SizedBox(width: 8),
              FilledButton.icon(
                onPressed: _busy ? null : _createBatch,
                icon: const Icon(Icons.add),
                label: const Text('Nouveau Lot'),
              ),
            ],
          ),
          if (verifiedDoc != null && verifiedDoc.status == 'verified')
            Container(
              margin: const EdgeInsets.only(top: 10),
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(
                color: const Color(0xFFECFDF5),
                borderRadius: BorderRadius.circular(12),
                border: Border.all(color: const Color(0xFF6EE7B7)),
              ),
              child: Row(
                children: [
                  const Icon(Icons.check_circle, color: Color(0xFF047857)),
                  const SizedBox(width: 10),
                  Expanded(
                    child: Text(
                      'Bon ${verifiedDoc.documentNumber} vérifié et prêt à être ajouté à un lot ouvert.',
                      style: const TextStyle(
                        fontWeight: FontWeight.w600,
                        color: Color(0xFF065F46),
                      ),
                    ),
                  ),
                ],
              ),
            ),
          if (_feedback != null) ...[
            const SizedBox(height: 10),
            Container(
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(
                color: _isError
                    ? const Color(0xFFFEF2F2)
                    : const Color(0xFFEFF6FF),
                borderRadius: BorderRadius.circular(12),
                border: Border.all(
                  color: _isError
                      ? const Color(0xFFFCA5A5)
                      : const Color(0xFF93C5FD),
                ),
              ),
              child: Text(
                _feedback!,
                style: TextStyle(
                  fontWeight: FontWeight.w600,
                  color: _isError
                      ? const Color(0xFF991B1B)
                      : const Color(0xFF1E3A8A),
                ),
              ),
            ),
          ],
          const SizedBox(height: 10),
          if (_loading && _batches.isEmpty)
            const Padding(
              padding: EdgeInsets.all(32),
              child: Center(child: CircularProgressIndicator()),
            )
          else if (_batches.isEmpty)
            const Card(
              child: Padding(
                padding: EdgeInsets.all(24),
                child: Column(
                  children: [
                    Icon(Icons.inventory_2_outlined,
                        size: 40, color: Color(0xFF94A3B8)),
                    SizedBox(height: 8),
                    Text(
                      'Aucun lot créé pour le moment. Appuyez sur « Nouveau Lot ».',
                      textAlign: TextAlign.center,
                      style: TextStyle(color: Color(0xFF64748B)),
                    ),
                  ],
                ),
              ),
            )
          else
            ..._batches.map((batch) {
              final progress = batch.targetCount > 0
                  ? (batch.totalDocuments / batch.targetCount).clamp(0.0, 1.0)
                  : 0.0;
              final isActive = widget.activeBatchId == batch.id;
              return Card(
                child: InkWell(
                  borderRadius: BorderRadius.circular(14),
                  onTap: () => _openBatchDetail(batch),
                  child: Padding(
                    padding: const EdgeInsets.all(14),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Row(
                          children: [
                            Expanded(
                              child: Text(
                                batch.batchCode,
                                style: const TextStyle(
                                  fontWeight: FontWeight.w700,
                                  fontFamily: 'monospace',
                                  fontSize: 15,
                                ),
                              ),
                            ),
                            StockFlowStatusBadge(status: batch.status),
                          ],
                        ),
                        const SizedBox(height: 4),
                        Text(batch.title),
                        const SizedBox(height: 8),
                        LinearProgressIndicator(
                          value: progress,
                          minHeight: 7,
                          borderRadius: BorderRadius.circular(999),
                        ),
                        const SizedBox(height: 4),
                        Text(
                          '${batch.totalDocuments} / ${batch.targetCount} Bons'
                          '${batch.registeredDocuments > 0 ? " • ${batch.registeredDocuments} enregistrés Sage" : ""}',
                          style: const TextStyle(
                            fontSize: 12,
                            color: Color(0xFF64748B),
                          ),
                        ),
                        const SizedBox(height: 10),
                        Wrap(
                          spacing: 8,
                          runSpacing: 6,
                          children: [
                            if (batch.status == 'open')
                              ChoiceChip(
                                label: Text(isActive
                                    ? 'Lot actif'
                                    : 'Définir actif'),
                                selected: isActive,
                                onSelected: (_) =>
                                    widget.onActiveBatchChanged?.call(
                                  isActive ? null : batch,
                                ),
                              ),
                            if (batch.status == 'open' &&
                                verifiedDoc != null &&
                                verifiedDoc.status == 'verified')
                              FilledButton(
                                onPressed:
                                    _busy ? null : () => _addVerifiedDoc(batch),
                                child: Text(
                                    'Ajouter ${verifiedDoc.documentNumber}'),
                              ),
                            if (batch.status == 'open')
                              OutlinedButton(
                                onPressed:
                                    _busy ? null : () => _submitBatch(batch),
                                child: const Text('Soumettre au Chef'),
                              ),
                          ],
                        ),
                      ],
                    ),
                  ),
                ),
              );
            }),
        ],
      ),
    );
  }
}

class _CreateBatchDialog extends StatefulWidget {
  const _CreateBatchDialog();

  @override
  State<_CreateBatchDialog> createState() => _CreateBatchDialogState();
}

class _CreateBatchDialogState extends State<_CreateBatchDialog> {
  final _titleCtrl = TextEditingController(text: 'Lot Magasinier');
  final _targetCtrl = TextEditingController(text: '40');

  @override
  void dispose() {
    _titleCtrl.dispose();
    _targetCtrl.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: const Text('Créer un nouveau Lot'),
      content: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          TextField(
            controller: _titleCtrl,
            decoration: const InputDecoration(labelText: 'Libellé du lot'),
          ),
          const SizedBox(height: 10),
          TextField(
            controller: _targetCtrl,
            keyboardType: TextInputType.number,
            decoration: const InputDecoration(labelText: 'Objectif Bons (30–50)'),
          ),
        ],
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(context),
          child: const Text('Annuler'),
        ),
        FilledButton(
          onPressed: () {
            final title = _titleCtrl.text.trim().isEmpty
                ? 'Lot Magasinier'
                : _titleCtrl.text.trim();
            final target =
                (int.tryParse(_targetCtrl.text.trim()) ?? 40).clamp(1, 100);
            Navigator.pop(context, (title: title, target: target));
          },
          child: const Text('Créer'),
        ),
      ],
    );
  }
}
