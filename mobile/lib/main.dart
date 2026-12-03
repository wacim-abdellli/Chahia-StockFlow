import 'package:flutter/material.dart';

import 'data/models/stockflow_models.dart';
import 'data/repositories/stockflow_repository.dart';
import 'data/services/offline_queue_service.dart';
import 'data/services/stockflow_api_client.dart';
import 'ui/core/theme.dart';
import 'ui/features/auth/login_screen.dart';
import 'ui/features/batches/batches_screen.dart';
import 'ui/features/capture/capture_screen.dart';
import 'ui/features/verification/verification_screen.dart';

const String defaultApiBaseUrl = String.fromEnvironment(
  'STOCKFLOW_API_URL',
  defaultValue: 'http://10.0.2.2:8000',
);

void main() {
  final apiClient = StockFlowApiClient(baseUrl: defaultApiBaseUrl);
  final queueService = OfflineQueueService();
  final repository = StockFlowRepository(
    apiClient: apiClient,
    queueService: queueService,
  );
  runApp(ChahiaStockFlowApp(repository: repository));
}

class ChahiaStockFlowApp extends StatefulWidget {
  const ChahiaStockFlowApp({super.key, required this.repository});

  final StockFlowRepository repository;

  @override
  State<ChahiaStockFlowApp> createState() => _ChahiaStockFlowAppState();
}

class _ChahiaStockFlowAppState extends State<ChahiaStockFlowApp> {
  UserProfile? _user;
  int _tabIndex = 0;
  DocumentDetailModel? _activeDoc;

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'Chahia StockFlow',
      theme: buildStockFlowTheme(),
      home: _user == null
          ? LoginScreen(
              repository: widget.repository,
              onAuthenticated: (profile) => setState(() => _user = profile),
            )
          : Scaffold(
              appBar: AppBar(
                title: Text('StockFlow — ${_user!.fullName}'),
                actions: [
                  IconButton(
                    icon: const Icon(Icons.logout),
                    onPressed: () {
                      widget.repository.apiClient.setToken(null);
                      setState(() {
                        _user = null;
                        _activeDoc = null;
                      });
                    },
                  ),
                ],
              ),
              body: IndexedStack(
                index: _tabIndex,
                children: [
                  CaptureScreen(
                    repository: widget.repository,
                    onDocumentReadyForReview: (doc) => setState(() {
                      _activeDoc = doc;
                      _tabIndex = 1;
                    }),
                  ),
                  VerificationScreen(
                    apiClient: widget.repository.apiClient,
                    document: _activeDoc,
                    onDocumentUpdated: (doc) => setState(() => _activeDoc = doc),
                    onDocumentConfirmed: (doc) => setState(() {
                      _activeDoc = doc;
                      _tabIndex = 2;
                    }),
                  ),
                  BatchesScreen(
                    apiClient: widget.repository.apiClient,
                    verifiedDocument: _activeDoc,
                  ),
                ],
              ),
              bottomNavigationBar: NavigationBar(
                selectedIndex: _tabIndex,
                onDestinationSelected: (idx) => setState(() => _tabIndex = idx),
                destinations: const [
                  NavigationDestination(
                    icon: Icon(Icons.camera_alt_outlined),
                    label: 'Capture',
                  ),
                  NavigationDestination(
                    icon: Icon(Icons.fact_check_outlined),
                    label: 'Vérifier',
                  ),
                  NavigationDestination(
                    icon: Icon(Icons.inventory_2_outlined),
                    label: 'Lots',
                  ),
                ],
              ),
            ),
    );
  }
}
