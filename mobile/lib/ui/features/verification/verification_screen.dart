import 'package:flutter/material.dart';

import '../../../data/models/stockflow_models.dart';
import '../../../data/services/stockflow_api_client.dart';

class VerificationScreen extends StatefulWidget {
  const VerificationScreen({
    super.key,
    required this.apiClient,
    required this.document,
    required this.onDocumentUpdated,
    required this.onDocumentConfirmed,
  });

  final StockFlowApiClient apiClient;
  final DocumentDetailModel? document;
  final void Function(DocumentDetailModel doc) onDocumentUpdated;
  final void Function(DocumentDetailModel doc) onDocumentConfirmed;

  @override
  State<VerificationScreen> createState() => _VerificationScreenState();
}

class _VerificationScreenState extends State<VerificationScreen> {
  List<SectionModel> _sections = [];
  bool _busy = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _loadSections();
  }

  Future<void> _loadSections() async {
    try {
      final list = await widget.apiClient.listSections();
      if (mounted) setState(() => _sections = list);
    } catch (_) {}
  }

  Future<void> _editLine(DocumentLineModel line) async {
    final doc = widget.document;
    if (doc == null) return;
    final codeCtrl = TextEditingController(
      text: line.enteredArticleCode ?? line.rawOcrCode ?? '',
    );
    final qtyCtrl = TextEditingController(
      text: line.quantity ?? line.rawOcrQty ?? '',
    );
    final unitCtrl = TextEditingController(text: line.unit ?? '');

    List<ArticleModel> candidates = [];
    try {
      candidates = await widget.apiClient.matchArticleCandidates(
        code: line.rawOcrCode,
        designation: line.rawOcrDesignation,
      );
    } catch (_) {}

    if (!mounted) return;
    final saved = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text('Vérifier ligne #${line.lineIndex}'),
        content: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text('OCR brut: ${line.rawOcrCode ?? "—"} | ${line.rawOcrQty ?? "—"}'),
              const SizedBox(height: 8),
              if (candidates.isNotEmpty) ...[
                const Text('Suggestions catalogue:',
                    style: TextStyle(fontWeight: FontWeight.bold)),
                Wrap(
                  spacing: 6,
                  children: candidates
                      .map(
                        (a) => ActionChip(
                          label: Text('${a.code} (${a.unit})'),
                          onPressed: () {
                            codeCtrl.text = a.code;
                            unitCtrl.text = a.unit;
                          },
                        ),
                      )
                      .toList(),
                ),
                const SizedBox(height: 10),
              ],
              TextField(
                controller: codeCtrl,
                decoration: const InputDecoration(labelText: 'Code article'),
              ),
              TextField(
                controller: qtyCtrl,
                keyboardType:
                    const TextInputType.numberWithOptions(decimal: true),
                decoration: const InputDecoration(labelText: 'Quantité'),
              ),
              TextField(
                controller: unitCtrl,
                decoration: const InputDecoration(labelText: 'Unité'),
              ),
            ],
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx, false),
            child: const Text('Annuler'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(ctx, true),
            child: const Text('Enregistrer ligne'),
          ),
        ],
      ),
    );

    if (saved != true) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final updated = await widget.apiClient.correctLine(
        documentId: doc.id,
        lineId: line.id,
        articleCode: codeCtrl.text.trim(),
        quantity: qtyCtrl.text.trim(),
        unit: unitCtrl.text.trim().isEmpty ? null : unitCtrl.text.trim(),
      );
      widget.onDocumentUpdated(updated);
    } catch (err) {
      if (mounted) setState(() => _error = err.toString());
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _confirmDocument() async {
    final doc = widget.document;
    if (doc == null) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final confirmed = await widget.apiClient.confirmDocument(doc.id);
      widget.onDocumentConfirmed(confirmed);
    } catch (err) {
      if (mounted) setState(() => _error = err.toString());
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final doc = widget.document;
    if (doc == null) {
      return const Center(
        child: Text('Capturez un Bon de sortie pour vérifier les lignes extraites.'),
      );
    }

    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        Card(
          child: Padding(
            padding: const EdgeInsets.all(12),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  '${doc.documentNumber} — ${doc.status}',
                  style: Theme.of(context).textTheme.titleMedium,
                ),
                const SizedBox(height: 8),
                if (doc.duplicateWarnings.isNotEmpty)
                  ...doc.duplicateWarnings.map(
                    (w) => Text(w, style: const TextStyle(color: Colors.orange)),
                  ),
                DropdownButtonFormField<int>(
                  initialValue: doc.sectionId,
                  decoration: const InputDecoration(labelText: 'Section / Département'),
                  items: _sections
                      .map(
                        (s) => DropdownMenuItem<int>(
                          value: s.id,
                          child: Text('${s.code} — ${s.name}'),
                        ),
                      )
                      .toList(),
                  onChanged: _busy
                      ? null
                      : (val) async {
                          if (val == null) return;
                          final updated = await widget.apiClient.updateHeader(
                            documentId: doc.id,
                            sectionId: val,
                          );
                          widget.onDocumentUpdated(updated);
                        },
                ),
              ],
            ),
          ),
        ),
        if (_error != null)
          Padding(
            padding: const EdgeInsets.symmetric(vertical: 8),
            child: Text(
              _error!,
              style: TextStyle(color: Theme.of(context).colorScheme.error),
            ),
          ),
        const SizedBox(height: 8),
        ...doc.lines.map(
          (line) => Card(
            color: line.needsReview ? Colors.amber.shade50 : Colors.green.shade50,
            child: ListTile(
              title: Text(
                line.enteredArticleCode ?? line.rawOcrCode ?? 'Article inconnu',
                style: const TextStyle(fontWeight: FontWeight.bold),
              ),
              subtitle: Text(
                'Qté: ${line.quantity ?? "?"} ${line.unit ?? ""} | OCR: ${line.rawOcrCode ?? "—"}',
              ),
              trailing: IconButton(
                icon: Icon(
                  line.needsReview ? Icons.warning_amber : Icons.edit,
                  color: line.needsReview ? Colors.deepOrange : Colors.blueGrey,
                ),
                onPressed: _busy ? null : () => _editLine(line),
              ),
            ),
          ),
        ),
        const SizedBox(height: 16),
        FilledButton.icon(
          key: const Key('confirm_bon_button'),
          onPressed: _busy ? null : _confirmDocument,
          icon: const Icon(Icons.check_circle),
          label: const Text('Confirmer ce Bon'),
        ),
      ],
    );
  }
}
