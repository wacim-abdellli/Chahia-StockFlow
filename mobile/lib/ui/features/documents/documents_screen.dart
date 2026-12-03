import 'package:flutter/material.dart';

import '../../../data/models/stockflow_models.dart';
import '../../../data/services/stockflow_api_client.dart';
import '../../core/theme.dart';

class DocumentsScreen extends StatefulWidget {
  const DocumentsScreen({
    super.key,
    required this.apiClient,
    required this.onOpenDocument,
    this.refreshTrigger = 0,
    this.onReturnedCountChanged,
  });

  final StockFlowApiClient apiClient;
  final void Function(DocumentDetailModel doc) onOpenDocument;
  final int refreshTrigger;
  final void Function(int count)? onReturnedCountChanged;

  @override
  State<DocumentsScreen> createState() => _DocumentsScreenState();
}

class _DocumentsScreenState extends State<DocumentsScreen> {
  final _searchCtrl = TextEditingController();
  List<DocumentSummaryModel> _docs = [];
  String _filter = 'all';
  bool _loading = false;
  String? _error;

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

  @override
  void dispose() {
    _searchCtrl.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      String? statusParam;
      bool returnedOnly = false;
      if (_filter == 'needs_correction') {
        statusParam = 'needs_correction,failed,draft';
      } else if (_filter == 'returned') {
        statusParam = 'needs_correction';
        returnedOnly = true;
      } else if (_filter == 'verified') {
        statusParam = 'verified';
      } else if (_filter == 'batched') {
        statusParam = 'batched,awaiting_manager,prepared_in_sage,registered_in_sage';
      }
      final items = await widget.apiClient.listDocuments(
        statusFilter: statusParam,
        search: _searchCtrl.text,
        returnedOnly: returnedOnly,
      );
      if (!mounted) return;
      setState(() => _docs = items);
      final attentionCount = items
          .where((d) =>
              d.status == 'needs_correction' ||
              d.status == 'failed' ||
              d.latestReturnComment != null)
          .length;
      if (_filter == 'all') {
        widget.onReturnedCountChanged?.call(attentionCount);
      }
    } catch (err) {
      if (mounted) setState(() => _error = formatFriendlyError(err));
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _openDoc(DocumentSummaryModel summary) async {
    setState(() => _loading = true);
    try {
      final full = await widget.apiClient.getDocument(summary.id);
      if (!mounted) return;
      widget.onOpenDocument(full);
    } catch (err) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(formatFriendlyError(err))),
      );
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _deleteDoc(DocumentSummaryModel summary) async {
    final confirm = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Supprimer ce Bon ?'),
        content: Text('Supprimer définitivement ${summary.documentNumber} ?'),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx, false),
            child: const Text('Annuler'),
          ),
          FilledButton(
            style: FilledButton.styleFrom(backgroundColor: const Color(0xFFDC2626)),
            onPressed: () => Navigator.pop(ctx, true),
            child: const Text('Supprimer'),
          ),
        ],
      ),
    );
    if (confirm != true) return;
    try {
      await widget.apiClient.deleteDocument(summary.id);
      await _load();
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
    return Column(
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(14, 12, 14, 6),
          child: TextField(
            controller: _searchCtrl,
            decoration: InputDecoration(
              hintText: 'Rechercher par N° Bon ou N° papier...',
              prefixIcon: const Icon(Icons.search),
              suffixIcon: _searchCtrl.text.isNotEmpty
                  ? IconButton(
                      icon: const Icon(Icons.clear),
                      onPressed: () {
                        _searchCtrl.clear();
                        _load();
                      },
                    )
                  : null,
            ),
            onSubmitted: (_) => _load(),
          ),
        ),
        SingleChildScrollView(
          scrollDirection: Axis.horizontal,
          padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 4),
          child: Row(
            children: [
              for (final entry in const [
                ('all', 'Tous'),
                ('needs_correction', 'À corriger'),
                ('returned', 'Renvoyés Chef'),
                ('verified', 'Vérifiés'),
                ('batched', 'En lot / Sage'),
              ])
                Padding(
                  padding: const EdgeInsets.only(right: 8),
                  child: FilterChip(
                    label: Text(entry.$2),
                    selected: _filter == entry.$1,
                    onSelected: (_) {
                      setState(() => _filter = entry.$1);
                      _load();
                    },
                  ),
                ),
            ],
          ),
        ),
        if (_error != null)
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 6),
            child: Text(
              _error!,
              style: const TextStyle(color: Color(0xFFB91C1C), fontWeight: FontWeight.w600),
            ),
          ),
        Expanded(
          child: RefreshIndicator(
            onRefresh: _load,
            child: _loading && _docs.isEmpty
                ? const Center(child: CircularProgressIndicator())
                : _docs.isEmpty
                    ? ListView(
                        children: const [
                          SizedBox(height: 60),
                          Icon(Icons.inbox_outlined, size: 48, color: Color(0xFF94A3B8)),
                          SizedBox(height: 8),
                          Center(
                            child: Text(
                              'Aucun Bon trouvé pour ce filtre.',
                              style: TextStyle(color: Color(0xFF64748B)),
                            ),
                          ),
                        ],
                      )
                    : ListView.builder(
                        padding: const EdgeInsets.all(14),
                        itemCount: _docs.length,
                        itemBuilder: (ctx, i) {
                          final doc = _docs[i];
                          final canDelete = doc.status == 'draft' ||
                              doc.status == 'needs_correction' ||
                              doc.status == 'failed' ||
                              doc.status == 'rejected';
                          return Card(
                            child: ListTile(
                              onTap: () => _openDoc(doc),
                              title: Row(
                                children: [
                                  Expanded(
                                    child: Text(
                                      doc.paperBonNumber != null
                                          ? '${doc.documentNumber} (N° ${doc.paperBonNumber})'
                                          : doc.documentNumber,
                                      style: const TextStyle(fontWeight: FontWeight.w700),
                                      overflow: TextOverflow.ellipsis,
                                    ),
                                  ),
                                  const SizedBox(width: 8),
                                  StockFlowStatusBadge(status: doc.status),
                                ],
                              ),
                              subtitle: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  const SizedBox(height: 4),
                                  Text(
                                    '${doc.lineCount} ligne(s) • '
                                    '${doc.needsReviewCount > 0 ? "${doc.needsReviewCount} à vérifier" : "OK"}',
                                  ),
                                  if (doc.latestReturnComment != null)
                                    Padding(
                                      padding: const EdgeInsets.only(top: 4),
                                      child: Text(
                                        'Chef : ${doc.latestReturnComment}',
                                        style: const TextStyle(
                                          color: Color(0xFFB91C1C),
                                          fontWeight: FontWeight.w600,
                                        ),
                                      ),
                                    ),
                                ],
                              ),
                              trailing: canDelete
                                  ? IconButton(
                                      icon: const Icon(Icons.delete_outline,
                                          color: Color(0xFFDC2626)),
                                      onPressed: () => _deleteDoc(doc),
                                    )
                                  : const Icon(Icons.chevron_right),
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
