import 'package:flutter/material.dart';

import 'data/models/stockflow_models.dart';
import 'data/repositories/stockflow_repository.dart';
import 'data/services/offline_queue_service.dart';
import 'data/services/stockflow_api_client.dart';
import 'ui/core/theme.dart';
import 'ui/features/auth/login_screen.dart';
import 'ui/features/batches/batches_screen.dart';
import 'ui/features/capture/capture_screen.dart';
import 'ui/features/documents/documents_screen.dart';
import 'ui/features/verification/verification_screen.dart';

const String defaultApiBaseUrl = String.fromEnvironment(
  'STOCKFLOW_API_URL',
  defaultValue: 'http://10.0.2.2:8000',
);

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  final apiClient = StockFlowApiClient(baseUrl: defaultApiBaseUrl);
  final queueService = OfflineQueueService();
  final repository = StockFlowRepository(
    apiClient: apiClient,
    queueService: queueService,
  );
  await repository.initializeConfig(fallbackBaseUrl: defaultApiBaseUrl);
  final restoredUser = await repository.tryRestoreSession();
  runApp(
    ChahiaStockFlowApp(
      repository: repository,
      initialUser: restoredUser,
    ),
  );
}

class ChahiaStockFlowApp extends StatefulWidget {
  const ChahiaStockFlowApp({
    super.key,
    required this.repository,
    this.initialUser,
  });

  final StockFlowRepository repository;
  final UserProfile? initialUser;

  @override
  State<ChahiaStockFlowApp> createState() => _ChahiaStockFlowAppState();
}

class _ChahiaStockFlowAppState extends State<ChahiaStockFlowApp> {
  final GlobalKey<ScaffoldMessengerState> _messengerKey =
      GlobalKey<ScaffoldMessengerState>();
  UserProfile? _user;
  int _tabIndex = 0;
  DocumentDetailModel? _activeDoc;
  BatchSummaryModel? _activeBatch;
  int _queueBadgeCount = 0;
  int _returnedBadgeCount = 0;
  int _refreshCounter = 0;

  @override
  void initState() {
    super.initState();
    _user = widget.initialUser;
    widget.repository.apiClient.onUnauthorized = _handleSessionExpired;
    _restoreActiveBatch();
  }

  Future<void> _restoreActiveBatch() async {
    if (_user == null) return;
    final batchId = await widget.repository.queueService.loadActiveBatchId();
    if (batchId == null) return;
    try {
      final batches = await widget.repository.apiClient.listBatches();
      final match = batches
          .where((b) => b.id == batchId && b.status == 'open')
          .firstOrNull;
      if (mounted) setState(() => _activeBatch = match);
    } catch (_) {}
  }

  void _handleSessionExpired() {
    if (!mounted || _user == null) return;
    widget.repository.queueService.saveToken(null);
    widget.repository.apiClient.setToken(null);
    setState(() {
      _user = null;
      _activeDoc = null;
      _activeBatch = null;
      _tabIndex = 0;
    });
    _messengerKey.currentState?.showSnackBar(
      const SnackBar(
        content: Text('Session expirée — veuillez vous reconnecter.'),
      ),
    );
  }

  Future<void> _confirmLogout() async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Se déconnecter ?'),
        content: const Text(
          'Les Bons sauvegardés hors-ligne restent conservés en sécurité pour votre compte.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx, false),
            child: const Text('Annuler'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(ctx, true),
            child: const Text('Déconnexion'),
          ),
        ],
      ),
    );
    if (ok != true || !mounted) return;
    await widget.repository.logout();
    if (!mounted) return;
    setState(() {
      _user = null;
      _activeDoc = null;
      _activeBatch = null;
      _tabIndex = 0;
      _queueBadgeCount = 0;
      _returnedBadgeCount = 0;
    });
  }

  void _setActiveBatch(BatchSummaryModel? batch) {
    setState(() => _activeBatch = batch);
    widget.repository.queueService.saveActiveBatchId(batch?.id);
  }

  @override
  Widget build(BuildContext context) {
    final reviewNeeded = _activeDoc?.lines.where((l) => l.needsReview).length ?? 0;

    return MaterialApp(
      title: 'Chahia StockFlow',
      debugShowCheckedModeBanner: false,
      scaffoldMessengerKey: _messengerKey,
      theme: buildStockFlowTheme(),
      home: _user == null
          ? LoginScreen(
              repository: widget.repository,
              onAuthenticated: (profile) {
                setState(() {
                  _user = profile;
                  _tabIndex = 0;
                  _refreshCounter++;
                });
                _restoreActiveBatch();
              },
            )
          : Scaffold(
              appBar: AppBar(
                title: Text('StockFlow — ${_user!.fullName}'),
                actions: [
                  IconButton(
                    tooltip: 'Déconnexion',
                    icon: const Icon(Icons.logout),
                    onPressed: _confirmLogout,
                  ),
                ],
              ),
              body: IndexedStack(
                index: _tabIndex,
                children: [
                  CaptureScreen(
                    repository: widget.repository,
                    activeBatch: _activeBatch,
                    onQueueChanged: (cnt) {
                      if (mounted && _queueBadgeCount != cnt) {
                        setState(() => _queueBadgeCount = cnt);
                      }
                    },
                    onDocumentReadyForReview: (doc) => setState(() {
                      _activeDoc = doc;
                      _tabIndex = 1;
                      _refreshCounter++;
                    }),
                  ),
                  VerificationScreen(
                    apiClient: widget.repository.apiClient,
                    document: _activeDoc,
                    activeBatch: _activeBatch,
                    onGoToCapture: () => setState(() => _tabIndex = 0),
                    onDocumentUpdated: (doc) => setState(() {
                      _activeDoc = doc;
                      _refreshCounter++;
                    }),
                    onDocumentDeleted: (_) => setState(() {
                      _activeDoc = null;
                      _tabIndex = 0;
                      _refreshCounter++;
                    }),
                    onAutoAttachedToBatch: (b) => _setActiveBatch(b),
                    onDocumentConfirmed: (doc) => setState(() {
                      _activeDoc = doc;
                      _tabIndex = 3;
                      _refreshCounter++;
                    }),
                  ),
                  DocumentsScreen(
                    apiClient: widget.repository.apiClient,
                    refreshTrigger: _refreshCounter,
                    onReturnedCountChanged: (cnt) {
                      if (mounted && _returnedBadgeCount != cnt) {
                        setState(() => _returnedBadgeCount = cnt);
                      }
                    },
                    onOpenDocument: (doc) => setState(() {
                      _activeDoc = doc;
                      _tabIndex = 1;
                    }),
                  ),
                  BatchesScreen(
                    apiClient: widget.repository.apiClient,
                    verifiedDocument: _activeDoc,
                    activeBatchId: _activeBatch?.id,
                    refreshTrigger: _refreshCounter,
                    onActiveBatchChanged: _setActiveBatch,
                    onDocumentUpdated: (doc) => setState(() {
                      _activeDoc = doc;
                      _refreshCounter++;
                    }),
                  ),
                ],
              ),
              bottomNavigationBar: NavigationBar(
                selectedIndex: _tabIndex,
                onDestinationSelected: (idx) => setState(() {
                  _tabIndex = idx;
                  if (idx == 2 || idx == 3) _refreshCounter++;
                }),
                destinations: [
                  NavigationDestination(
                    icon: Badge(
                      isLabelVisible: _queueBadgeCount > 0,
                      label: Text('$_queueBadgeCount'),
                      child: const Icon(Icons.camera_alt_outlined),
                    ),
                    label: 'Capture',
                  ),
                  NavigationDestination(
                    icon: Badge(
                      isLabelVisible: reviewNeeded > 0,
                      label: Text('$reviewNeeded'),
                      child: const Icon(Icons.fact_check_outlined),
                    ),
                    label: 'Vérifier',
                  ),
                  NavigationDestination(
                    icon: Badge(
                      isLabelVisible: _returnedBadgeCount > 0,
                      label: Text('$_returnedBadgeCount'),
                      child: const Icon(Icons.receipt_long_outlined),
                    ),
                    label: 'Mes Bons',
                  ),
                  const NavigationDestination(
                    icon: Icon(Icons.inventory_2_outlined),
                    label: 'Lots',
                  ),
                ],
              ),
            ),
    );
  }
}
