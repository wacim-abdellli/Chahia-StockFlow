import 'package:flutter/material.dart';

import '../../../data/models/stockflow_models.dart';
import '../../../data/repositories/stockflow_repository.dart';
import '../../core/theme.dart';

class LoginScreen extends StatefulWidget {
  const LoginScreen({
    super.key,
    required this.repository,
    required this.onAuthenticated,
    this.sessionExpiredMessage,
  });

  final StockFlowRepository repository;
  final void Function(UserProfile user) onAuthenticated;
  final String? sessionExpiredMessage;

  @override
  State<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends State<LoginScreen> {
  final _formKey = GlobalKey<FormState>();
  final _usernameCtrl = TextEditingController();
  final _passwordCtrl = TextEditingController();
  bool _loading = false;
  bool _obscurePassword = true;
  String? _error;

  @override
  void initState() {
    super.initState();
    _error = widget.sessionExpiredMessage;
  }

  @override
  void didUpdateWidget(covariant LoginScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.sessionExpiredMessage != oldWidget.sessionExpiredMessage &&
        widget.sessionExpiredMessage != null) {
      _error = widget.sessionExpiredMessage;
    }
  }

  @override
  void dispose() {
    _usernameCtrl.dispose();
    _passwordCtrl.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    if (!_formKey.currentState!.validate()) return;
    FocusScope.of(context).unfocus();
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final user = await widget.repository.login(
        _usernameCtrl.text.trim(),
        _passwordCtrl.text,
      );
      if (!mounted) return;
      widget.onAuthenticated(user);
    } catch (err) {
      if (!mounted) return;
      setState(() => _error = formatFriendlyError(err));
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _openServerSettings() async {
    final savedUrl = await showDialog<String>(
      context: context,
      builder: (_) => _ServerSettingsDialog(
        repository: widget.repository,
        initialUrl: widget.repository.apiClient.baseUrl,
      ),
    );
    if (savedUrl != null && mounted) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('Serveur : $savedUrl')),
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: StockFlowTheme.slateBg,
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.symmetric(horizontal: 24, vertical: 20),
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 400),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Center(
                    child: Container(
                      width: 56,
                      height: 56,
                      decoration: BoxDecoration(
                        color: StockFlowTheme.ink,
                        borderRadius: BorderRadius.circular(16),
                      ),
                      child: const Icon(
                        Icons.qr_code_scanner_rounded,
                        color: Colors.white,
                        size: 28,
                      ),
                    ),
                  ),
                  const SizedBox(height: 16),
                  const Text(
                    'Chahia StockFlow',
                    textAlign: TextAlign.center,
                    style: TextStyle(
                      fontSize: 22,
                      fontWeight: FontWeight.w800,
                      color: StockFlowTheme.ink,
                      letterSpacing: -0.4,
                    ),
                  ),
                  const SizedBox(height: 4),
                  const Text(
                    'Bons de sortie · Magasinier',
                    textAlign: TextAlign.center,
                    style: TextStyle(
                      fontSize: 13.5,
                      color: StockFlowTheme.slateMuted,
                    ),
                  ),
                  const SizedBox(height: 28),
                  Card(
                    child: Padding(
                      padding: const EdgeInsets.all(20),
                      child: Form(
                        key: _formKey,
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          children: [
                            TextFormField(
                              controller: _usernameCtrl,
                              textInputAction: TextInputAction.next,
                              autocorrect: false,
                              enableSuggestions: false,
                              decoration: const InputDecoration(
                                labelText: 'Identifiant',
                                hintText: 'worker',
                                prefixIcon: Icon(Icons.person_outline, size: 20),
                              ),
                              validator: (val) =>
                                  (val == null || val.trim().isEmpty)
                                      ? 'Saisissez votre identifiant'
                                      : null,
                            ),
                            const SizedBox(height: 14),
                            TextFormField(
                              controller: _passwordCtrl,
                              obscureText: _obscurePassword,
                              textInputAction: TextInputAction.done,
                              onFieldSubmitted: (_) => _submit(),
                              decoration: InputDecoration(
                                labelText: 'Mot de passe',
                                prefixIcon:
                                    const Icon(Icons.lock_outline, size: 20),
                                suffixIcon: IconButton(
                                  onPressed: () => setState(
                                    () => _obscurePassword = !_obscurePassword,
                                  ),
                                  icon: Icon(
                                    _obscurePassword
                                        ? Icons.visibility_outlined
                                        : Icons.visibility_off_outlined,
                                    size: 20,
                                  ),
                                ),
                              ),
                              validator: (val) => (val == null || val.isEmpty)
                                  ? 'Saisissez votre mot de passe'
                                  : null,
                            ),
                            if (_error != null) ...[
                              const SizedBox(height: 14),
                              Container(
                                padding: const EdgeInsets.all(12),
                                decoration: BoxDecoration(
                                  color: StockFlowTheme.roseSoft,
                                  borderRadius: BorderRadius.circular(10),
                                ),
                                child: Row(
                                  children: [
                                    const Icon(
                                      Icons.error_outline,
                                      size: 18,
                                      color: StockFlowTheme.rose,
                                    ),
                                    const SizedBox(width: 8),
                                    Expanded(
                                      child: Text(
                                        _error!,
                                        style: const TextStyle(
                                          color: StockFlowTheme.rose,
                                          fontSize: 12.5,
                                          fontWeight: FontWeight.w500,
                                        ),
                                      ),
                                    ),
                                  ],
                                ),
                              ),
                            ],
                            const SizedBox(height: 18),
                            FilledButton(
                              onPressed: _loading ? null : _submit,
                              child: _loading
                                  ? const SizedBox(
                                      width: 20,
                                      height: 20,
                                      child: CircularProgressIndicator(
                                        strokeWidth: 2.2,
                                        color: Colors.white,
                                      ),
                                    )
                                  : const Text('Se connecter'),
                            ),
                          ],
                        ),
                      ),
                    ),
                  ),
                  const SizedBox(height: 12),
                  Center(
                    child: TextButton.icon(
                      onPressed: _loading ? null : _openServerSettings,
                      icon: const Icon(Icons.dns_outlined, size: 17),
                      label: Text(
                        'Serveur : ${widget.repository.apiClient.baseUrl}',
                        style: const TextStyle(
                          color: StockFlowTheme.slateMuted,
                          fontSize: 12.5,
                          fontWeight: FontWeight.w500,
                        ),
                      ),
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _ServerSettingsDialog extends StatefulWidget {
  const _ServerSettingsDialog({
    required this.repository,
    required this.initialUrl,
  });

  final StockFlowRepository repository;
  final String initialUrl;

  @override
  State<_ServerSettingsDialog> createState() => _ServerSettingsDialogState();
}

class _ServerSettingsDialogState extends State<_ServerSettingsDialog> {
  late final TextEditingController _ctrl;
  bool _checking = false;
  String? _statusMsg;
  bool _ok = false;

  @override
  void initState() {
    super.initState();
    _ctrl = TextEditingController(text: widget.initialUrl);
  }

  @override
  void dispose() {
    _ctrl.dispose();
    super.dispose();
  }

  Future<void> _test() async {
    setState(() {
      _checking = true;
      _statusMsg = null;
    });
    final candidate = _ctrl.text.trim().replaceAll(RegExp(r'/+$'), '');
    final prev = widget.repository.apiClient.baseUrl;
    widget.repository.apiClient.setBaseUrl(candidate);
    final ok = await widget.repository.apiClient.checkHealth();
    widget.repository.apiClient.setBaseUrl(prev);
    if (!mounted) return;
    setState(() {
      _checking = false;
      _ok = ok;
      _statusMsg = ok ? 'Connexion OK' : 'Serveur inaccessible';
    });
  }

  Future<void> _save() async {
    final cleaned = _ctrl.text.trim().replaceAll(RegExp(r'/+$'), '');
    if (!cleaned.startsWith('http://') && !cleaned.startsWith('https://')) {
      setState(() {
        _ok = false;
        _statusMsg = 'URL invalide (http://...)';
      });
      return;
    }
    widget.repository.apiClient.setBaseUrl(cleaned);
    await widget.repository.queueService.saveServerUrl(cleaned);
    if (!mounted) return;
    Navigator.of(context).pop(cleaned);
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: const Text('Adresse du serveur', style: TextStyle(fontSize: 17)),
      content: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          TextField(
            controller: _ctrl,
            keyboardType: TextInputType.url,
            decoration: const InputDecoration(
              labelText: 'URL API',
              hintText: 'http://127.0.0.1:8000',
            ),
          ),
          if (_statusMsg != null) ...[
            const SizedBox(height: 10),
            Text(
              _statusMsg!,
              style: TextStyle(
                fontSize: 12.5,
                fontWeight: FontWeight.w600,
                color: _ok ? StockFlowTheme.emerald : StockFlowTheme.rose,
              ),
            ),
          ],
        ],
      ),
      actions: [
        TextButton(
          onPressed: _checking ? null : _test,
          child: Text(_checking ? 'Test…' : 'Tester'),
        ),
        TextButton(
          onPressed: () => Navigator.of(context).pop(),
          child: const Text('Annuler'),
        ),
        FilledButton(
          onPressed: _checking ? null : _save,
          child: const Text('Enregistrer'),
        ),
      ],
    );
  }
}
