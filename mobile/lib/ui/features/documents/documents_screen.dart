import 'package:flutter/material.dart';

import '../../../data/models/stockflow_models.dart';
import '../../../data/services/stockflow_api_client.dart';
import '../../core/theme.dart';

class DocumentsScreen extends StatefulWidget {
  const DocumentsScreen({
    super.key,
    required this.apiClient,
    required this.onSelectDocument,
    this.refreshTrigger = 0,
    this.onReturnedCountChanged,
    this.onDeletedDocumentId,
  });

  final StockFlowApiClient apiClient;
  final void Function(DocumentDetailModel doc) onSelectDocument;
  final int refreshTrigger;
  final void Function(int count)? onReturnedCountChanged;
  final void Function(String deletedId)? onDeletedDocumentId;

  @override
  State<DocumentsScreen> createState() => _DocumentsScreenState();
}

class _DocumentsScreenState extends State<DocumentsScreen> {
  List<DocumentSummaryModel> _docs = const [];
  bool _loading = true;
  String? _error;
  String _filter = 'todo'; // 'todo' | 'verified' | 'all'
  int? _lastReportedAttention;

  static const Set<String> _deletableStatuses = {
    'draft',
    'needs_correction',
    'failed',
    'rejected',
  };

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void didUpdateWidget(covariant DocumentsScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.refreshTrigger != oldWidget.refreshTrigger) {
      _load();
    }
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final list = await widget.apiClient.listDocuments(limit: 100);
      if (!mounted) return;
      setState(() {
        _docs = list;
        _loading = false;
      });
      final attentionCount = list
          .where((d) =>
              d.status == 'needs_correction' ||
              d.status == 'failed' ||
              d.latestReturnComment != null)
          .length;
      if (attentionCount != _lastReportedAttention) {
        _lastReportedAttention = attentionCount;
        widget.onReturnedCountChanged?.call(attentionCount);
      }
    } catch (err) {
      if (!mounted) return;
      setState(() {
        _error = formatFriendlyError(err);
        _loading = false;
      });
    }
  }

  Future<void> _openDoc(DocumentSummaryModel summary) async {
    try {
      final full = await widget.apiClient.getDocument(summary.id);
      if (!mounted) return;
      widget.onSelectDocument(full);
    } catch (err) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(formatFriendlyError(err))),
      );
    }
  }

  Future<void> _deleteDoc(DocumentSummaryModel summary) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Supprimer ce Bon ?'),
        content: Text('Supprimer ${summary.documentNumber} ?'),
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
    try {
      await widget.apiClient.deleteDocument(summary.id);
      if (!mounted) return;
      widget.onDeletedDocumentId?.call(summary.id);
      await _load();
    } catch (err) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(formatFriendlyError(err))),
      );
    }
  }

  List<DocumentSummaryModel> get _filteredDocs {
    return switch (_filter) {
      'todo' => _docs
          .where((d) =>
              d.status == 'needs_correction' ||
              d.status == 'draft' ||
              d.status == 'failed')
          .toList(),
      'verified' => _docs
          .where((d) =>
              d.status == 'verified' ||
              d.status == 'batched' ||
              d.status == 'awaiting_manager')
          .toList(),
      _ => _docs,
    };
  }

  @override
  Widget build(BuildContext context) {
    final visibleDocs = _filteredDocs;

    return Column(
      children: [
        Container(
          color: StockFlowTheme.slateSurface,
          padding: const EdgeInsets.fromLTRB(16, 8, 8, 8),
          child: Row(
            children: [
              Expanded(
                child: SingleChildScrollView(
                  scrollDirection: Axis.horizontal,
                  child: Row(
                    children: [
                      _FilterChip(
                        label: 'À faire',
                        selected: _filter == 'todo',
                        onTap: () => setState(() => _filter = 'todo'),
                      ),
                      const SizedBox(width: 6),
                      _FilterChip(
                        label: 'Vérifiés',
                        selected: _filter == 'verified',
                        onTap: () => setState(() => _filter = 'verified'),
                      ),
                      const SizedBox(width: 6),
                      _FilterChip(
                        label: 'Tous',
                        selected: _filter == 'all',
                        onTap: () => setState(() => _filter = 'all'),
                      ),
                    ],
                  ),
                ),
              ),
              IconButton(
                onPressed: _loading ? null : _load,
                icon: const Icon(Icons.refresh, size: 20),
                tooltip: 'Actualiser',
              ),
            ],
          ),
        ),
        const Divider(height: 1),
        Expanded(
          child: RefreshIndicator(
            onRefresh: _load,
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
                              onPressed: _load,
                              child: const Text('Réessayer'),
                            ),
                          ),
                        ],
                      )
                    : visibleDocs.isEmpty
                        ? ListView(
                            padding: const EdgeInsets.all(32),
                            children: const [
                              Icon(
                                Icons.receipt_long_outlined,
                                size: 46,
                                color: StockFlowTheme.slateMuted,
                              ),
                              SizedBox(height: 10),
                              Text(
                                'Aucun Bon dans cette vue',
                                textAlign: TextAlign.center,
                                style: TextStyle(
                                  fontSize: 15,
                                  fontWeight: FontWeight.w600,
                                  color: StockFlowTheme.ink,
                                ),
                              ),
                            ],
                          )
                        : ListView.separated(
                            padding: const EdgeInsets.all(16),
                            itemCount: visibleDocs.length,
                            separatorBuilder: (_, _) =>
                                const SizedBox(height: 8),
                            itemBuilder: (_, idx) {
                              final doc = visibleDocs[idx];
                              final canDelete =
                                  _deletableStatuses.contains(doc.status);
                              return Material(
                                color: StockFlowTheme.slateSurface,
                                borderRadius: BorderRadius.circular(12),
                                child: InkWell(
                                  onTap: () => _openDoc(doc),
                                  borderRadius: BorderRadius.circular(12),
                                  child: Container(
                                    padding: const EdgeInsets.symmetric(
                                      horizontal: 14,
                                      vertical: 12,
                                    ),
                                    decoration: BoxDecoration(
                                      borderRadius: BorderRadius.circular(12),
                                      border: Border.all(
                                        color: doc.latestReturnComment != null
                                            ? StockFlowTheme.amber
                                                .withValues(alpha: 0.6)
                                            : StockFlowTheme.slateBorder,
                                      ),
                                    ),
                                    child: Row(
                                      children: [
                                        Expanded(
                                          child: Column(
                                            crossAxisAlignment:
                                                CrossAxisAlignment.start,
                                            children: [
                                              Row(
                                                children: [
                                                  Flexible(
                                                    child: Text(
                                                      doc.paperBonNumber
                                                                  ?.isNotEmpty ==
                                                              true
                                                          ? 'Bon n° ${doc.paperBonNumber}'
                                                          : doc.documentNumber,
                                                      maxLines: 1,
                                                      overflow:
                                                          TextOverflow.ellipsis,
                                                      style: const TextStyle(
                                                        fontSize: 14.5,
                                                        fontWeight:
                                                            FontWeight.w700,
                                                        color:
                                                            StockFlowTheme.ink,
                                                      ),
                                                    ),
                                                  ),
                                                  const SizedBox(width: 8),
                                                  StockFlowStatusBadge(
                                                    status: doc.status,
                                                  ),
                                                ],
                                              ),
                                              const SizedBox(height: 4),
                                              Text(
                                                '${doc.documentNumber} · ${doc.lineCount} article(s)',
                                                maxLines: 1,
                                                overflow: TextOverflow.ellipsis,
                                                style: const TextStyle(
                                                  fontSize: 12,
                                                  color: StockFlowTheme
                                                      .slateMuted,
                                                ),
                                              ),
                                              if (doc.latestReturnComment !=
                                                      null &&
                                                  doc.latestReturnComment!
                                                      .isNotEmpty)
                                                Padding(
                                                  padding:
                                                      const EdgeInsets.only(
                                                          top: 4),
                                                  child: Text(
                                                    'Chef : ${doc.latestReturnComment}',
                                                    maxLines: 1,
                                                    overflow:
                                                        TextOverflow.ellipsis,
                                                    style: const TextStyle(
                                                      fontSize: 12,
                                                      fontWeight:
                                                          FontWeight.w600,
                                                      color:
                                                          StockFlowTheme.amber,
                                                    ),
                                                  ),
                                                ),
                                            ],
                                          ),
                                        ),
                                        if (canDelete)
                                          IconButton(
                                            icon: const Icon(
                                              Icons.delete_outline,
                                              size: 19,
                                              color: StockFlowTheme.slateMuted,
                                            ),
                                            onPressed: () => _deleteDoc(doc),
                                          )
                                        else
                                          const Icon(
                                            Icons.chevron_right,
                                            size: 20,
                                            color: StockFlowTheme.slateMuted,
                                          ),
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

class _FilterChip extends StatelessWidget {
  const _FilterChip({
    required this.label,
    required this.selected,
    required this.onTap,
  });

  final String label;
  final bool selected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return ChoiceChip(
      label: Text(label),
      selected: selected,
      showCheckmark: false,
      onSelected: (_) => onTap(),
      selectedColor: StockFlowTheme.emeraldSoft,
      backgroundColor: StockFlowTheme.slateBg,
      side: BorderSide(
        color: selected ? StockFlowTheme.emerald : StockFlowTheme.slateBorder,
      ),
      labelStyle: TextStyle(
        fontSize: 12.5,
        fontWeight: FontWeight.w600,
        color: selected ? StockFlowTheme.emerald : StockFlowTheme.slateMuted,
      ),
    );
  }
}
