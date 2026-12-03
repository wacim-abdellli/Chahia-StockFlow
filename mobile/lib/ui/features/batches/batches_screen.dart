import 'package:flutter/material.dart';

import '../../../data/models/stockflow_models.dart';
import '../../../data/services/stockflow_api_client.dart';
import '../../core/theme.dart';

class BatchesScreen extends StatefulWidget {
  const BatchesScreen({
    super.key,
    required this.apiClient,
    required this.activeBatchId,
    this.onActiveBatchChanged,
    this.onSelectDocument,
    this.refreshTrigger = 0,
  });

  final StockFlowApiClient apiClient;
  final String? activeBatchId;
  final void Function(BatchSummaryModel? batch)? onActiveBatchChanged;
  final void Function(DocumentDetailModel doc)? onSelectDocument;
  final int refreshTrigger;

  @override
  State<BatchesScreen> createState() => _BatchesScreenState();
}

class _BatchesScreenState extends State<BatchesScreen> {
  List<BatchSummaryModel> _batches = const [];
  bool _loading = true;
  String? _error;
  String? _lastNotifiedSignature;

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

  void _notifyActiveBatchIfChanged(BatchSummaryModel? batch) {
    final sig = batch == null
        ? 'none'
        : '${batch.id}:${batch.totalDocuments}:${batch.status}';
    if (sig == _lastNotifiedSignature) return;
    _lastNotifiedSignature = sig;
    widget.onActiveBatchChanged?.call(batch);
  }

  Future<void> _loadBatches() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final list = await widget.apiClient.listBatches();
      if (!mounted) return;
      setState(() {
        _batches = list;
        _loading = false;
      });
      if (widget.activeBatchId != null) {
        final match = list.where((b) => b.id == widget.activeBatchId).toList();
        _notifyActiveBatchIfChanged(match.isNotEmpty ? match.first : null);
      } else {
        _lastNotifiedSignature = 'none';
      }
    } catch (err) {
      if (!mounted) return;
      setState(() {
        _error = formatFriendlyError(err);
        _loading = false;
      });
    }
  }

  Future<void> _createBatch() async {
    final payload = await showDialog<({String title, int target})>(
      context: context,
      builder: (_) => const _CreateBatchDialog(),
    );
    if (payload == null || !mounted) return;
    try {
      final created = await widget.apiClient.createBatch(
        payload.title,
        targetCount: payload.target,
      );
      if (!mounted) return;
      _notifyActiveBatchIfChanged(created);
      await _loadBatches();
    } catch (err) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(formatFriendlyError(err))),
      );
    }
  }

  Future<void> _addVerifiedDoc(BatchSummaryModel batch) async {
    try {
      final verifiedDocs =
          await widget.apiClient.listDocuments(statusFilter: 'verified');
      if (!mounted) return;
      if (verifiedDocs.isEmpty) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(
            content: Text('Aucun Bon vérifié disponible. Vérifiez d\'abord un Bon.'),
          ),
        );
        return;
      }
      final picked = await showModalBottomSheet<DocumentSummaryModel>(
        context: context,
        backgroundColor: Colors.white,
        shape: const RoundedRectangleBorder(
          borderRadius: BorderRadius.vertical(top: Radius.circular(20)),
        ),
        builder: (ctx) => ListView.separated(
          shrinkWrap: true,
          padding: const EdgeInsets.all(16),
          itemCount: verifiedDocs.length,
          separatorBuilder: (_, _) => const Divider(height: 1),
          itemBuilder: (_, idx) {
            final doc = verifiedDocs[idx];
            return ListTile(
              onTap: () => Navigator.of(ctx).pop(doc),
              title: Text(
                doc.paperBonNumber?.isNotEmpty == true
                    ? 'Bon n° ${doc.paperBonNumber}'
                    : doc.documentNumber,
                style: const TextStyle(fontWeight: FontWeight.w600),
              ),
              subtitle: Text('${doc.documentNumber} · ${doc.lineCount} article(s)'),
              trailing: const Icon(Icons.add_circle_outline,
                  color: StockFlowTheme.emerald),
            );
          },
        ),
      );
      if (picked == null || !mounted) return;
      await widget.apiClient.addDocumentToBatch(
        batchId: batch.id,
        documentId: picked.id,
      );
      if (!mounted) return;
      await _loadBatches();
    } catch (err) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(formatFriendlyError(err))),
      );
    }
  }

  Future<void> _submitBatch(BatchSummaryModel batch) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Envoyer au Chef ?'),
        content: Text(
          'Soumettre "${batch.title}" (${batch.totalDocuments} Bon(s)) pour validation ?',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(ctx).pop(false),
            child: const Text('Annuler'),
          ),
          FilledButton(
            onPressed: () => Navigator.of(ctx).pop(true),
            child: const Text('Envoyer'),
          ),
        ],
      ),
    );
    if (confirmed != true || !mounted) return;
    try {
      await widget.apiClient.submitBatch(batch.id);
      if (!mounted) return;
      if (widget.activeBatchId == batch.id) {
        _notifyActiveBatchIfChanged(null);
      }
      await _loadBatches();
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Lot envoyé au Chef.')),
      );
    } catch (err) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(formatFriendlyError(err))),
      );
    }
  }

  Future<void> _openBatchDetail(BatchSummaryModel batch) async {
    try {
      final detail = await widget.apiClient.getBatchDetail(batch.id);
      if (!mounted) return;
      await showModalBottomSheet<void>(
        context: context,
        isScrollControlled: true,
        backgroundColor: Colors.white,
        shape: const RoundedRectangleBorder(
          borderRadius: BorderRadius.vertical(top: Radius.circular(20)),
        ),
        builder: (ctx) => DraggableScrollableSheet(
          expand: false,
          initialChildSize: 0.65,
          maxChildSize: 0.9,
          builder: (_, scrollCtrl) => Column(
            children: [
              Padding(
                padding: const EdgeInsets.fromLTRB(16, 14, 10, 10),
                child: Row(
                  children: [
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            detail.batch.title,
                            style: const TextStyle(
                              fontSize: 16,
                              fontWeight: FontWeight.w700,
                            ),
                          ),
                          Text(
                            '${detail.batch.batchCode} · ${detail.batch.totalDocuments} Bon(s)',
                            style: const TextStyle(
                              fontSize: 12.5,
                              color: StockFlowTheme.slateMuted,
                            ),
                          ),
                        ],
                      ),
                    ),
                    IconButton(
                      onPressed: () => Navigator.of(ctx).pop(),
                      icon: const Icon(Icons.close),
                    ),
                  ],
                ),
              ),
              const Divider(height: 1),
              Expanded(
                child: detail.documents.isEmpty
                    ? const Center(
                        child: Text(
                          'Aucun Bon dans ce lot.',
                          style: TextStyle(color: StockFlowTheme.slateMuted),
                        ),
                      )
                    : ListView.separated(
                        controller: scrollCtrl,
                        padding: const EdgeInsets.all(14),
                        itemCount: detail.documents.length,
                        separatorBuilder: (_, _) => const SizedBox(height: 8),
                        itemBuilder: (_, idx) {
                          final doc = detail.documents[idx];
                          return ListTile(
                            shape: RoundedRectangleBorder(
                              borderRadius: BorderRadius.circular(12),
                              side: const BorderSide(
                                  color: StockFlowTheme.slateBorder),
                            ),
                            onTap: widget.onSelectDocument == null
                                ? null
                                : () async {
                                    Navigator.of(ctx).pop();
                                    final full = await widget.apiClient
                                        .getDocument(doc.id);
                                    widget.onSelectDocument?.call(full);
                                  },
                            title: Text(
                              doc.paperBonNumber?.isNotEmpty == true
                                  ? 'Bon n° ${doc.paperBonNumber}'
                                  : doc.documentNumber,
                              style: const TextStyle(fontWeight: FontWeight.w600),
                            ),
                            subtitle: Text(
                              '${doc.documentNumber} · ${doc.lineCount} article(s)',
                              style: const TextStyle(fontSize: 12),
                            ),
                            trailing: detail.batch.status == 'open'
                                ? IconButton(
                                    icon: const Icon(Icons.close, size: 18),
                                    onPressed: () async {
                                      await widget.apiClient
                                          .removeDocumentFromBatch(
                                        batchId: detail.batch.id,
                                        documentId: doc.id,
                                      );
                                      if (!ctx.mounted) return;
                                      Navigator.of(ctx).pop();
                                      _loadBatches();
                                    },
                                  )
                                : StockFlowStatusBadge(status: doc.status),
                          );
                        },
                      ),
              ),
            ],
          ),
        ),
      );
    } catch (err) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(formatFriendlyError(err))),
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    return Column(
      children: [
        Container(
          color: StockFlowTheme.slateSurface,
          padding: const EdgeInsets.fromLTRB(16, 10, 16, 10),
          child: Row(
            children: [
              Expanded(
                child: Text(
                  'Mes Lots (${_batches.length})',
                  style: const TextStyle(
                    fontSize: 15,
                    fontWeight: FontWeight.w700,
                    color: StockFlowTheme.ink,
                  ),
                ),
              ),
              FilledButton.icon(
                style: FilledButton.styleFrom(
                  minimumSize: const Size(0, 40),
                  padding: const EdgeInsets.symmetric(horizontal: 14),
                ),
                onPressed: _createBatch,
                icon: const Icon(Icons.add, size: 18),
                label: const Text('Nouveau lot'),
              ),
            ],
          ),
        ),
        const Divider(height: 1),
        Expanded(
          child: RefreshIndicator(
            onRefresh: _loadBatches,
            color: StockFlowTheme.emerald,
            child: _loading
                ? const Center(
                    child: CircularProgressIndicator(
                      color: StockFlowTheme.emerald,
                    ),
                  )
                : _error != null
                    ? ListView(
                        padding: const EdgeInsets.all(24),
                        children: [
                          Text(
                            _error!,
                            textAlign: TextAlign.center,
                            style: const TextStyle(color: StockFlowTheme.rose),
                          ),
                          const SizedBox(height: 12),
                          Center(
                            child: OutlinedButton(
                              onPressed: _loadBatches,
                              child: const Text('Réessayer'),
                            ),
                          ),
                        ],
                      )
                    : _batches.isEmpty
                        ? ListView(
                            padding: const EdgeInsets.all(32),
                            children: const [
                              Icon(
                                Icons.inventory_2_outlined,
                                size: 46,
                                color: StockFlowTheme.slateMuted,
                              ),
                              SizedBox(height: 10),
                              Text(
                                'Aucun lot pour le moment',
                                textAlign: TextAlign.center,
                                style: TextStyle(
                                  fontSize: 15,
                                  fontWeight: FontWeight.w600,
                                ),
                              ),
                              SizedBox(height: 4),
                              Text(
                                'Appuyez sur "Nouveau lot" pour commencer.',
                                textAlign: TextAlign.center,
                                style: TextStyle(
                                  fontSize: 12.5,
                                  color: StockFlowTheme.slateMuted,
                                ),
                              ),
                            ],
                          )
                        : ListView.separated(
                            padding: const EdgeInsets.all(16),
                            itemCount: _batches.length,
                            separatorBuilder: (_, _) =>
                                const SizedBox(height: 10),
                            itemBuilder: (_, idx) {
                              final b = _batches[idx];
                              final isActive = widget.activeBatchId == b.id;
                              final isOpen = b.status == 'open';
                              final ratio = b.targetCount > 0
                                  ? (b.totalDocuments / b.targetCount)
                                      .clamp(0.0, 1.0)
                                  : 0.0;

                              return Card(
                                shape: RoundedRectangleBorder(
                                  borderRadius: BorderRadius.circular(14),
                                  side: BorderSide(
                                    color: isActive
                                        ? StockFlowTheme.emerald
                                        : StockFlowTheme.slateBorder,
                                    width: isActive ? 1.5 : 1,
                                  ),
                                ),
                                child: InkWell(
                                  onTap: () => _openBatchDetail(b),
                                  borderRadius: BorderRadius.circular(14),
                                  child: Padding(
                                    padding: const EdgeInsets.all(14),
                                    child: Column(
                                      crossAxisAlignment:
                                          CrossAxisAlignment.stretch,
                                      children: [
                                        Row(
                                          children: [
                                            Expanded(
                                              child: Column(
                                                crossAxisAlignment:
                                                    CrossAxisAlignment.start,
                                                children: [
                                                  Text(
                                                    b.title,
                                                    maxLines: 1,
                                                    overflow:
                                                        TextOverflow.ellipsis,
                                                    style: const TextStyle(
                                                      fontSize: 15,
                                                      fontWeight:
                                                          FontWeight.w700,
                                                      color: StockFlowTheme.ink,
                                                    ),
                                                  ),
                                                  Text(
                                                    '${b.batchCode} · ${b.totalDocuments}/${b.targetCount} Bons',
                                                    style: const TextStyle(
                                                      fontSize: 12.5,
                                                      color: StockFlowTheme
                                                          .slateMuted,
                                                    ),
                                                  ),
                                                ],
                                              ),
                                            ),
                                            StockFlowStatusBadge(
                                                status: b.status),
                                          ],
                                        ),
                                        const SizedBox(height: 10),
                                        ClipRRect(
                                          borderRadius:
                                              BorderRadius.circular(999),
                                          child: LinearProgressIndicator(
                                            value: ratio,
                                            minHeight: 6,
                                            backgroundColor:
                                                const Color(0xFFF1F5F9),
                                            color: StockFlowTheme.emerald,
                                          ),
                                        ),
                                        if (isOpen) ...[
                                          const SizedBox(height: 12),
                                          Wrap(
                                            spacing: 8,
                                            runSpacing: 8,
                                            crossAxisAlignment:
                                                WrapCrossAlignment.center,
                                            children: [
                                              if (!isActive)
                                                OutlinedButton(
                                                  style:
                                                      OutlinedButton.styleFrom(
                                                    minimumSize:
                                                        const Size(0, 38),
                                                    padding: const EdgeInsets
                                                        .symmetric(
                                                        horizontal: 12),
                                                  ),
                                                  onPressed: () =>
                                                      _notifyActiveBatchIfChanged(
                                                          b),
                                                  child:
                                                      const Text('Activer'),
                                                )
                                              else
                                                Container(
                                                  padding: const EdgeInsets
                                                      .symmetric(
                                                      horizontal: 10,
                                                      vertical: 6),
                                                  decoration: BoxDecoration(
                                                    color: StockFlowTheme
                                                        .emeraldSoft,
                                                    borderRadius:
                                                        BorderRadius.circular(
                                                            999),
                                                  ),
                                                  child: const Text(
                                                    'Actif',
                                                    style: TextStyle(
                                                      fontSize: 12,
                                                      fontWeight:
                                                          FontWeight.w700,
                                                      color: StockFlowTheme
                                                          .emerald,
                                                    ),
                                                  ),
                                                ),
                                              OutlinedButton(
                                                style: OutlinedButton.styleFrom(
                                                  minimumSize:
                                                      const Size(0, 38),
                                                  padding: const EdgeInsets
                                                      .symmetric(
                                                      horizontal: 12),
                                                ),
                                                onPressed: () =>
                                                    _addVerifiedDoc(b),
                                                child: const Text('+ Bon'),
                                              ),
                                              if (b.totalDocuments > 0)
                                                FilledButton(
                                                  style: FilledButton.styleFrom(
                                                    minimumSize:
                                                        const Size(0, 38),
                                                    padding: const EdgeInsets
                                                        .symmetric(
                                                        horizontal: 14),
                                                  ),
                                                  onPressed: () =>
                                                      _submitBatch(b),
                                                  child: const Text(
                                                      'Envoyer au Chef'),
                                                ),
                                            ],
                                          ),
                                        ],
                                      ],
                                    ),
                                  ),
                                ),
                              );
                            },
                          ),
          ),
        ),
      ],
    );
  }
}

class _CreateBatchDialog extends StatefulWidget {
  const _CreateBatchDialog();

  @override
  State<_CreateBatchDialog> createState() => _CreateBatchDialogState();
}

class _CreateBatchDialogState extends State<_CreateBatchDialog> {
  late final TextEditingController _titleCtrl;
  late final TextEditingController _targetCtrl;
  String? _error;

  @override
  void initState() {
    super.initState();
    final now = DateTime.now();
    _titleCtrl = TextEditingController(
      text: 'Lot ${now.day.toString().padLeft(2, '0')}/${now.month.toString().padLeft(2, '0')}',
    );
    _targetCtrl = TextEditingController(text: '40');
  }

  @override
  void dispose() {
    _titleCtrl.dispose();
    _targetCtrl.dispose();
    super.dispose();
  }

  void _submit() {
    final title = _titleCtrl.text.trim();
    if (title.isEmpty) {
      setState(() => _error = 'Saisissez un titre.');
      return;
    }
    final target = int.tryParse(_targetCtrl.text.trim()) ?? 40;
    if (target < 1 || target > 100) {
      setState(() => _error = 'Objectif entre 1 et 100.');
      return;
    }
    Navigator.of(context).pop((title: title, target: target));
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: const Text('Nouveau lot', style: TextStyle(fontSize: 17)),
      content: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          TextField(
            controller: _titleCtrl,
            decoration: const InputDecoration(labelText: 'Nom du lot'),
          ),
          const SizedBox(height: 12),
          TextField(
            controller: _targetCtrl,
            keyboardType: TextInputType.number,
            decoration: const InputDecoration(
              labelText: 'Nombre cible de Bons',
            ),
          ),
          if (_error != null) ...[
            const SizedBox(height: 8),
            Text(
              _error!,
              style: const TextStyle(color: StockFlowTheme.rose, fontSize: 12),
            ),
          ],
        ],
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.of(context).pop(),
          child: const Text('Annuler'),
        ),
        FilledButton(
          onPressed: _submit,
          child: const Text('Créer'),
        ),
      ],
    );
  }
}
