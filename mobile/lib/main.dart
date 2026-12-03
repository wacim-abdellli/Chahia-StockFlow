import 'dart:typed_data';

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

const String _envApiUrl = String.fromEnvironment(
  'STOCKFLOW_API_URL',
  defaultValue: 'http://127.0.0.1:8000',
);

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  final queueService = OfflineQueueService();
  final apiClient = StockFlowApiClient(baseUrl: _envApiUrl);
  final repository = StockFlowRepository(
    apiClient: apiClient,
    queueService: queueService,
  );
  await repository.initializeConfig(fallbackBaseUrl: _envApiUrl);
  runApp(StockFlowApp(repository: repository));
}

class StockFlowApp extends StatefulWidget {
  const StockFlowApp({super.key, required this.repository});

  final StockFlowRepository repository;

  @override
  State<StockFlowApp> createState() => _StockFlowAppState();
}

class _StockFlowAppState extends State<StockFlowApp> {
  UserProfile? _user;
  bool _bootstrapping = true;
  String? _sessionExpiredMsg;

  @override
  void initState() {
    super.initState();
    widget.repository.apiClient.onUnauthorized = () {
      if (!mounted) return;
      widget.repository.queueService.saveToken(null);
      setState(() {
        _user = null;
        _sessionExpiredMsg = 'Session expirée — veuillez vous reconnecter.';
      });
    };
    _restoreSession();
  }

  Future<void> _restoreSession() async {
    final restored = await widget.repository.tryRestoreSession();
    if (!mounted) return;
    setState(() {
      _user = restored;
      _bootstrapping = false;
    });
  }

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'Chahia StockFlow',
      debugShowCheckedModeBanner: false,
      theme: StockFlowTheme.buildTheme(),
      home: _bootstrapping
          ? const Scaffold(
              body: Center(
                child: CircularProgressIndicator(
                  color: StockFlowTheme.emerald,
                ),
              ),
            )
          : _user == null
              ? LoginScreen(
                  repository: widget.repository,
                  sessionExpiredMessage: _sessionExpiredMsg,
                  onAuthenticated: (user) => setState(() {
                    _user = user;
                    _sessionExpiredMsg = null;
                  }),
                )
              : _WorkerShell(
                  repository: widget.repository,
                  user: _user!,
                  onLoggedOut: () => setState(() => _user = null),
                ),
    );
  }
}

class _WorkerShell extends StatefulWidget {
  const _WorkerShell({
    required this.repository,
    required this.user,
    required this.onLoggedOut,
  });

  final StockFlowRepository repository;
  final UserProfile user;
  final VoidCallback onLoggedOut;

  @override
  State<_WorkerShell> createState() => _WorkerShellState();
}

class _WorkerShellState extends State<_WorkerShell> {
  int _tabIndex = 0;
  DocumentDetailModel? _activeDocument;
  Uint8List? _activeImageBytes;
  String? _activeImageDocId;
  BatchSummaryModel? _activeBatch;
  String? _savedBatchId;
  int _docsRefreshTick = 0;
  int _batchesRefreshTick = 0;
  bool _docsDirty = false;
  bool _batchesDirty = false;
  int _attentionCount = 0;
  int _failedQueueCount = 0;

  @override
  void initState() {
    super.initState();
    _restoreActiveBatch();
  }

  Future<void> _restoreActiveBatch() async {
    final savedId = await widget.repository.queueService.loadActiveBatchId();
    if (!mounted || savedId == null) return;
    _savedBatchId = savedId;
    try {
      final batches = await widget.repository.apiClient.listBatches();
      final match = batches.where((b) => b.id == savedId && b.status == 'open');
      if (match.isNotEmpty && mounted) {
        setState(() => _activeBatch = match.first);
      } else {
        await widget.repository.queueService.saveActiveBatchId(null);
      }
    } catch (_) {
      // Server may be offline; retry when opening Lots.
    }
  }

  void _setActiveBatch(BatchSummaryModel? batch) {
    final clean = (batch != null && batch.status == 'open') ? batch : null;
    if (clean?.id == _activeBatch?.id &&
        clean?.totalDocuments == _activeBatch?.totalDocuments &&
        clean?.status == _activeBatch?.status) {
      return;
    }
    setState(() {
      _activeBatch = clean;
      _savedBatchId = clean?.id;
    });
    widget.repository.queueService.saveActiveBatchId(clean?.id);
  }

  Future<void> _confirmLogout() async {
    final yes = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Déconnexion'),
        content: const Text('Quitter votre session StockFlow ?'),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(ctx).pop(false),
            child: const Text('Annuler'),
          ),
          FilledButton(
            onPressed: () => Navigator.of(ctx).pop(true),
            child: const Text('Se déconnecter'),
          ),
        ],
      ),
    );
    if (yes != true) return;
    await widget.repository.logout();
    if (!mounted) return;
    widget.onLoggedOut();
  }

  @override
  Widget build(BuildContext context) {
    final activeBatchId = _activeBatch?.id ?? _savedBatchId;
    final needsFix = _activeDocument != null &&
        (_activeDocument!.status == 'needs_correction' ||
            _activeDocument!.status == 'draft');

    return Scaffold(
      appBar: AppBar(
        title: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text('StockFlow'),
            Text(
              widget.user.fullName,
              style: const TextStyle(
                fontSize: 11.5,
                fontWeight: FontWeight.w500,
                color: StockFlowTheme.slateMuted,
              ),
            ),
          ],
        ),
        actions: [
          IconButton(
            onPressed: _confirmLogout,
            icon: const Icon(Icons.logout_rounded, size: 20),
            tooltip: 'Déconnexion',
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
              if (cnt != _failedQueueCount && mounted) {
                setState(() => _failedQueueCount = cnt);
              }
            },
            onDocumentUploaded: (doc, [localBytes]) {
              setState(() {
                _activeDocument = doc;
                _activeImageBytes = localBytes;
                _activeImageDocId = localBytes != null ? doc.id : null;
                _tabIndex = 1;
                _docsDirty = true;
              });
            },
            onNavigateToBatches: () {
              setState(() {
                _tabIndex = 3;
                if (_batchesDirty) {
                  _batchesRefreshTick++;
                  _batchesDirty = false;
                }
              });
            },
          ),
          VerificationScreen(
            apiClient: widget.repository.apiClient,
            document: _activeDocument,
            activeBatch: _activeBatch,
            initialImageBytes: _activeImageBytes,
            initialImageDocId: _activeImageDocId,
            onDocumentUpdated: (updated) {
              setState(() {
                _activeDocument = updated;
                _docsDirty = true;
                _batchesDirty = true;
              });
            },
            onDocumentDeleted: (_) {
              setState(() {
                _activeDocument = null;
                _activeImageBytes = null;
                _activeImageDocId = null;
                _tabIndex = 2;
                _docsRefreshTick++;
                _batchesDirty = true;
              });
            },
            onBackToCapture: () => setState(() => _tabIndex = 0),
            onGoToDocuments: () => setState(() {
              _tabIndex = 2;
              _docsRefreshTick++;
              _docsDirty = false;
            }),
            onAutoAttachedToBatch: (batch) {
              _setActiveBatch(batch);
              setState(() {
                _docsDirty = true;
                _batchesDirty = true;
              });
            },
            onOpenBatchTab: () => setState(() {
              _tabIndex = 3;
              _batchesRefreshTick++;
              _batchesDirty = false;
            }),
          ),
          DocumentsScreen(
            apiClient: widget.repository.apiClient,
            refreshTrigger: _docsRefreshTick,
            onReturnedCountChanged: (cnt) {
              if (cnt != _attentionCount && mounted) {
                setState(() => _attentionCount = cnt);
              }
            },
            onDeletedDocumentId: (deletedId) {
              setState(() {
                if (_activeDocument?.id == deletedId) {
                  _activeDocument = null;
                  _activeImageBytes = null;
                  _activeImageDocId = null;
                }
                _batchesDirty = true;
              });
            },
            onSelectDocument: (doc) {
              setState(() {
                _activeDocument = doc;
                _activeImageBytes = null;
                _activeImageDocId = null;
                _tabIndex = 1;
              });
            },
          ),
          BatchesScreen(
            apiClient: widget.repository.apiClient,
            activeBatchId: activeBatchId,
            refreshTrigger: _batchesRefreshTick,
            onActiveBatchChanged: _setActiveBatch,
            onSelectDocument: (doc) {
              setState(() {
                _activeDocument = doc;
                _activeImageBytes = null;
                _activeImageDocId = null;
                _tabIndex = 1;
              });
            },
          ),
        ],
      ),
      bottomNavigationBar: NavigationBar(
        selectedIndex: _tabIndex,
        onDestinationSelected: (idx) {
          setState(() {
            _tabIndex = idx;
            if (idx == 2 && _docsDirty) {
              _docsRefreshTick++;
              _docsDirty = false;
            }
            if (idx == 3 && _batchesDirty) {
              _batchesRefreshTick++;
              _batchesDirty = false;
            }
          });
        },
        destinations: [
          NavigationDestination(
            icon: Badge(
              isLabelVisible: _failedQueueCount > 0,
              label: Text('$_failedQueueCount'),
              child: const Icon(Icons.camera_alt_outlined),
            ),
            selectedIcon: const Icon(Icons.camera_alt),
            label: 'Scanner',
          ),
          NavigationDestination(
            icon: Badge(
              isLabelVisible: needsFix,
              child: const Icon(Icons.fact_check_outlined),
            ),
            selectedIcon: const Icon(Icons.fact_check),
            label: 'Vérifier',
          ),
          NavigationDestination(
            icon: Badge(
              isLabelVisible: _attentionCount > 0,
              label: Text('$_attentionCount'),
              child: const Icon(Icons.receipt_long_outlined),
            ),
            selectedIcon: const Icon(Icons.receipt_long),
            label: 'Mes Bons',
          ),
          const NavigationDestination(
            icon: Icon(Icons.inventory_2_outlined),
            selectedIcon: Icon(Icons.inventory_2),
            label: 'Lots',
          ),
        ],
      ),
    );
  }
}
