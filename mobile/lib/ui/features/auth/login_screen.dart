import 'package:flutter/material.dart';

import '../../../data/models/stockflow_models.dart';
import '../../../data/repositories/stockflow_repository.dart';
import '../../core/theme.dart';

class LoginScreen extends StatefulWidget {
  const LoginScreen({
    super.key,
    required this.repository,
    required this.onAuthenticated,
  });

  final StockFlowRepository repository;
  final void Function(UserProfile profile) onAuthenticated;

  @override
  State<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends State<LoginScreen> {
  final _usernameController = TextEditingController();
  final _passwordController = TextEditingController();
  bool _loading = false;
  bool _obscurePassword = true;
  String? _error;

  @override
  void dispose() {
    _usernameController.dispose();
    _passwordController.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    final user = _usernameController.text.trim();
    final pass = _passwordController.text;
    if (user.isEmpty || pass.isEmpty) {
      setState(() => _error = 'Veuillez saisir votre identifiant et mot de passe.');
      return;
    }

    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final profile = await widget.repository.login(user, pass);
      if (mounted) widget.onAuthenticated(profile);
    } catch (err) {
      if (mounted) {
        setState(() => _error = formatFriendlyError(err));
      }
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _openServerSettings() async {
    await showDialog<void>(
      context: context,
      builder: (ctx) => _ServerSettingsDialog(repository: widget.repository),
    );
    if (mounted) setState(() {});
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: const Text('Chahia StockFlow — Magasinier'),
        actions: [
          IconButton(
            tooltip: 'Configurer le serveur',
            icon: const Icon(Icons.settings_ethernet),
            onPressed: _loading ? null : _openServerSettings,
          ),
        ],
      ),
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(20),
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 420),
              child: Card(
                child: Padding(
                  padding: const EdgeInsets.all(22),
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      Row(
                        children: [
                          Container(
                            width: 44,
                            height: 44,
                            decoration: BoxDecoration(
                              color: const Color(0xFFD1FAE5),
                              borderRadius: BorderRadius.circular(12),
                            ),
                            child: const Icon(
                              Icons.warehouse_rounded,
                              color: Color(0xFF047857),
                            ),
                          ),
                          const SizedBox(width: 12),
                          Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(
                                  'Connexion Dépôt',
                                  style: Theme.of(context)
                                      .textTheme
                                      .headlineSmall
                                      ?.copyWith(fontWeight: FontWeight.w700),
                                ),
                                const Text(
                                  'Les Abattoirs Chahia • Bons de sortie',
                                  style: TextStyle(
                                    fontSize: 12,
                                    color: Color(0xFF64748B),
                                  ),
                                ),
                              ],
                            ),
                          ),
                        ],
                      ),
                      const SizedBox(height: 18),
                      if (_error != null)
                        Container(
                          margin: const EdgeInsets.only(bottom: 14),
                          padding: const EdgeInsets.all(12),
                          decoration: BoxDecoration(
                            color: const Color(0xFFFEE2E2),
                            borderRadius: BorderRadius.circular(10),
                            border: Border.all(
                              color: const Color(0xFFFCA5A5),
                            ),
                          ),
                          child: Row(
                            children: [
                              const Icon(
                                Icons.error_outline,
                                color: Color(0xFFB91C1C),
                                size: 20,
                              ),
                              const SizedBox(width: 8),
                              Expanded(
                                child: Text(
                                  _error!,
                                  style: const TextStyle(
                                    color: Color(0xFF991B1B),
                                    fontWeight: FontWeight.w500,
                                  ),
                                ),
                              ),
                            ],
                          ),
                        ),
                      TextField(
                        key: const Key('login_username_field'),
                        controller: _usernameController,
                        textInputAction: TextInputAction.next,
                        autocorrect: false,
                        enableSuggestions: false,
                        decoration: const InputDecoration(
                          labelText: 'Identifiant',
                          prefixIcon: Icon(Icons.person_outline),
                        ),
                      ),
                      const SizedBox(height: 12),
                      TextField(
                        key: const Key('login_password_field'),
                        controller: _passwordController,
                        obscureText: _obscurePassword,
                        textInputAction: TextInputAction.done,
                        onSubmitted: (_) => _loading ? null : _submit(),
                        decoration: InputDecoration(
                          labelText: 'Mot de passe',
                          prefixIcon: const Icon(Icons.lock_outline),
                          suffixIcon: IconButton(
                            tooltip: _obscurePassword ? 'Afficher' : 'Masquer',
                            icon: Icon(
                              _obscurePassword
                                  ? Icons.visibility_outlined
                                  : Icons.visibility_off_outlined,
                            ),
                            onPressed: () => setState(
                              () => _obscurePassword = !_obscurePassword,
                            ),
                          ),
                        ),
                      ),
                      const SizedBox(height: 18),
                      FilledButton.icon(
                        key: const Key('login_submit_button'),
                        onPressed: _loading ? null : _submit,
                        icon: _loading
                            ? const SizedBox(
                                width: 18,
                                height: 18,
                                child: CircularProgressIndicator(
                                  strokeWidth: 2,
                                  color: Colors.white,
                                ),
                              )
                            : const Icon(Icons.login_rounded),
                        label: Text(_loading ? 'Connexion...' : 'Se connecter'),
                      ),
                      const SizedBox(height: 12),
                      InkWell(
                        onTap: _loading ? null : _openServerSettings,
                        borderRadius: BorderRadius.circular(8),
                        child: Padding(
                          padding: const EdgeInsets.symmetric(vertical: 6),
                          child: Row(
                            mainAxisAlignment: MainAxisAlignment.center,
                            children: [
                              const Icon(
                                Icons.dns_outlined,
                                size: 15,
                                color: Color(0xFF64748B),
                              ),
                              const SizedBox(width: 6),
                              Flexible(
                                child: Text(
                                  'Serveur : ${widget.repository.apiClient.baseUrl}',
                                  overflow: TextOverflow.ellipsis,
                                  style: const TextStyle(
                                    fontSize: 12,
                                    color: Color(0xFF64748B),
                                  ),
                                ),
                              ),
                            ],
                          ),
                        ),
                      ),
                    ],
                  ),
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _ServerSettingsDialog extends StatefulWidget {
  const _ServerSettingsDialog({required this.repository});

  final StockFlowRepository repository;

  @override
  State<_ServerSettingsDialog> createState() => _ServerSettingsDialogState();
}

class _ServerSettingsDialogState extends State<_ServerSettingsDialog> {
  late final TextEditingController _urlCtrl;
  String? _pingMessage;
  bool? _pingOk;
  bool _testing = false;

  @override
  void initState() {
    super.initState();
    _urlCtrl = TextEditingController(text: widget.repository.apiClient.baseUrl);
  }

  @override
  void dispose() {
    _urlCtrl.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: const Text('Serveur StockFlow'),
      content: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            const Text(
              'Adresse du backend (USB: http://127.0.0.1:8000, Wi-Fi: IP du PC).',
              style: TextStyle(fontSize: 13, color: Color(0xFF475569)),
            ),
            const SizedBox(height: 10),
            TextField(
              controller: _urlCtrl,
              keyboardType: TextInputType.url,
              autocorrect: false,
              decoration: const InputDecoration(
                labelText: 'URL API',
                hintText: 'http://127.0.0.1:8000',
              ),
            ),
            const SizedBox(height: 8),
            Wrap(
              spacing: 6,
              children: [
                ActionChip(
                  label: const Text('Câble USB (127.0.0.1)'),
                  onPressed: () =>
                      setState(() => _urlCtrl.text = 'http://127.0.0.1:8000'),
                ),
                ActionChip(
                  label: const Text('Émulateur (10.0.2.2)'),
                  onPressed: () =>
                      setState(() => _urlCtrl.text = 'http://10.0.2.2:8000'),
                ),
              ],
            ),
            if (_urlCtrl.text.trim().startsWith('http://'))
              const Padding(
                padding: EdgeInsets.only(top: 8),
                child: Text(
                  'Connexion HTTP locale active (utilisez HTTPS hors réseau interne).',
                  style: TextStyle(fontSize: 12, color: Color(0xFFB45309)),
                ),
              ),
            if (_pingMessage != null)
              Padding(
                padding: const EdgeInsets.only(top: 10),
                child: Text(
                  _pingMessage!,
                  style: TextStyle(
                    fontWeight: FontWeight.w600,
                    color: _pingOk == true
                        ? const Color(0xFF15803D)
                        : const Color(0xFFB91C1C),
                  ),
                ),
              ),
          ],
        ),
      ),
      actions: [
        TextButton(
          onPressed: _testing
              ? null
              : () async {
                  final candidate = _urlCtrl.text.trim();
                  if (candidate.isEmpty) return;
                  setState(() {
                    _testing = true;
                    _pingMessage = null;
                  });
                  widget.repository.apiClient.setBaseUrl(candidate);
                  try {
                    final ok = await widget.repository.apiClient.checkHealth();
                    if (!mounted) return;
                    setState(() {
                      _pingOk = ok;
                      _pingMessage =
                          ok ? 'Serveur joignable !' : 'Réponse inattendue';
                    });
                  } catch (e) {
                    if (!mounted) return;
                    setState(() {
                      _pingOk = false;
                      _pingMessage = formatFriendlyError(e);
                    });
                  } finally {
                    if (mounted) setState(() => _testing = false);
                  }
                },
          child: Text(_testing ? 'Test...' : 'Tester'),
        ),
        TextButton(
          onPressed: () => Navigator.pop(context),
          child: const Text('Annuler'),
        ),
        FilledButton(
          onPressed: () async {
            final candidate = _urlCtrl.text.trim();
            if (candidate.isNotEmpty) {
              widget.repository.apiClient.setBaseUrl(candidate);
              await widget.repository.queueService.saveServerUrl(candidate);
            }
            if (context.mounted) Navigator.pop(context);
          },
          child: const Text('Enregistrer'),
        ),
      ],
    );
  }
}
