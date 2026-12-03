import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:chahia_stockflow/data/models/stockflow_models.dart';
import 'package:chahia_stockflow/data/repositories/stockflow_repository.dart';
import 'package:chahia_stockflow/data/services/offline_queue_service.dart';
import 'package:chahia_stockflow/data/services/stockflow_api_client.dart';
import 'package:chahia_stockflow/main.dart';
import 'package:chahia_stockflow/ui/features/batches/batches_screen.dart';
import 'package:chahia_stockflow/ui/features/verification/verification_screen.dart';

void main() {
  test('OfflineQueueService persists and updates failed captures for retry', () async {
    SharedPreferences.setMockInitialValues({});
    final queue = OfflineQueueService();
    queue.setUserScope('worker1');

    final mockClient = MockClient((request) async {
      return http.Response('{"detail":"Network offline"}', 503);
    });
    final api = StockFlowApiClient(baseUrl: 'http://localhost:8000', httpClient: mockClient);
    final repo = StockFlowRepository(apiClient: api, queueService: queue);

    final (queued, doc) = await repo.captureAndUploadOrQueue(
      imageBytes: Uint8List.fromList([1, 2, 3, 4]),
      filename: 'bon_test.jpg',
    );
    expect(doc, isNull);
    expect(queued.status, 'failed');

    final stored = await queue.listQueue();
    expect(stored.length, 1);
    expect(stored.first.idempotencyKey, queued.idempotencyKey);
  });

  testWidgets('Worker login flow navigates to 4 tabs including Mes Bons', (tester) async {
    SharedPreferences.setMockInitialValues({});
    final mockClient = MockClient((request) async {
      if (request.url.path == '/api/v1/auth/login') {
        return http.Response(
          jsonEncode({'access_token': 'jwt-token', 'token_type': 'bearer', 'expires_in_minutes': 480}),
          200,
        );
      }
      if (request.url.path == '/api/v1/auth/me') {
        return http.Response(
          jsonEncode({
            'id': 'u1',
            'username': 'worker1',
            'full_name': 'Magasinier 1',
            'role_name': 'worker',
            'is_active': true,
          }),
          200,
        );
      }
      if (request.url.path == '/api/v1/catalogue/sections' ||
          request.url.path == '/api/v1/batches' ||
          request.url.path == '/api/v1/documents') {
        return http.Response(jsonEncode([]), 200);
      }
      return http.Response('{}', 404);
    });

    final api = StockFlowApiClient(baseUrl: 'http://localhost:8000', httpClient: mockClient);
    final repo = StockFlowRepository(
      apiClient: api,
      queueService: OfflineQueueService(),
    );

    await tester.pumpWidget(ChahiaStockFlowApp(repository: repo));
    expect(find.text('Connexion Dépôt'), findsOneWidget);

    await tester.enterText(find.byKey(const Key('login_username_field')), 'worker1');
    await tester.enterText(find.byKey(const Key('login_password_field')), 'WorkerPass123!');
    await tester.tap(find.byKey(const Key('login_submit_button')));
    await tester.pumpAndSettle();

    expect(find.text('StockFlow — Magasinier 1'), findsOneWidget);
    expect(find.text('Capture'), findsOneWidget);
    expect(find.text('Vérifier'), findsOneWidget);
    expect(find.text('Mes Bons'), findsOneWidget);
    expect(find.text('Lots'), findsOneWidget);
  });

  testWidgets('VerificationScreen highlights lines, deletes spurious line, and confirms Bon', (tester) async {
    bool confirmedCalled = false;
    bool deleteCalled = false;
    final mockClient = MockClient((request) async {
      if (request.url.path == '/api/v1/catalogue/sections') {
        return http.Response(
          jsonEncode([{'id': 1, 'code': 'ABAT', 'name': 'Abattage'}]),
          200,
        );
      }
      if (request.url.path == '/api/v1/documents/doc1/lines/l2' && request.method == 'DELETE') {
        deleteCalled = true;
        return http.Response(
          jsonEncode({
            'id': 'doc1',
            'document_number': 'BON-2026-0001',
            'section_id': 1,
            'status': 'needs_correction',
            'lines': [
              {
                'id': 'l1',
                'line_index': 1,
                'entered_article_code': 'ART-102',
                'quantity': '3',
                'unit': 'BOITE',
                'match_type': 'exact',
                'needs_review': false,
                'is_confirmed': false,
              }
            ],
            'duplicate_warnings': [],
          }),
          200,
        );
      }
      if (request.url.path == '/api/v1/documents/doc1/confirm') {
        confirmedCalled = true;
        return http.Response(
          jsonEncode({
            'id': 'doc1',
            'document_number': 'BON-2026-0001',
            'section_id': 1,
            'status': 'verified',
            'lines': [],
            'duplicate_warnings': [],
          }),
          200,
        );
      }
      return http.Response('{}', 404);
    });
    final api = StockFlowApiClient(baseUrl: 'http://localhost:8000', httpClient: mockClient);
    DocumentDetailModel currentDoc = const DocumentDetailModel(
      id: 'doc1',
      documentNumber: 'BON-2026-0001',
      sectionId: 1,
      status: 'needs_correction',
      latestReturnComment: 'Vérifier quantité servie',
      lines: [
        DocumentLineModel(
          id: 'l1',
          lineIndex: 1,
          rawOcrCode: 'ART-102',
          enteredArticleCode: 'ART-102',
          quantity: '3',
          unit: 'BOITE',
          matchType: 'exact',
          needsReview: false,
          isConfirmed: false,
        ),
        DocumentLineModel(
          id: 'l2',
          lineIndex: 2,
          rawOcrCode: 'NOISE',
          enteredArticleCode: 'NOISE',
          quantity: '1',
          unit: 'UN',
          matchType: 'unmatched',
          needsReview: true,
          isConfirmed: false,
        ),
      ],
      duplicateWarnings: [],
    );

    await tester.pumpWidget(
      MaterialApp(
        home: StatefulBuilder(
          builder: (ctx, setState) => Scaffold(
            body: VerificationScreen(
              apiClient: api,
              document: currentDoc,
              onDocumentUpdated: (updated) => setState(() => currentDoc = updated),
              onDocumentConfirmed: (_) {},
            ),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Motif du Chef : Vérifier quantité servie'), findsOneWidget);
    expect(find.text('ART-102'), findsOneWidget);

    await tester.drag(find.byType(ListView), const Offset(0, -350));
    await tester.pumpAndSettle();
    await tester.tap(find.byTooltip('Supprimer ligne').last);
    await tester.pumpAndSettle();
    expect(deleteCalled, isTrue);

    await tester.tap(find.byKey(const Key('confirm_bon_button')));
    await tester.pumpAndSettle();
    expect(confirmedCalled, isTrue);
  });

  testWidgets('BatchesScreen creates a new lot without controller disposal error', (tester) async {
    bool createCalled = false;
    final mockClient = MockClient((request) async {
      if (request.url.path == '/api/v1/batches' && request.method == 'GET') {
        return http.Response(jsonEncode([]), 200);
      }
      if (request.url.path == '/api/v1/batches' && request.method == 'POST') {
        createCalled = true;
        return http.Response(
          jsonEncode({
            'id': 'b1',
            'batch_code': 'BATCH-20261203-001',
            'title': 'Lot Test 1',
            'status': 'open',
            'target_count': 40,
            'document_count': 0,
            'registered_count': 0,
          }),
          201,
        );
      }
      return http.Response('{}', 404);
    });
    final api = StockFlowApiClient(baseUrl: 'http://localhost:8000', httpClient: mockClient);

    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: BatchesScreen(apiClient: api),
        ),
      ),
    );
    await tester.pumpAndSettle();

    await tester.tap(find.text('Nouveau Lot'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Créer'));
    await tester.pumpAndSettle();

    expect(createCalled, isTrue);
  });
}
