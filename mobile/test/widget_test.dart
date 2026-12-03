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
import 'package:chahia_stockflow/ui/features/verification/verification_screen.dart';

void main() {
  test('OfflineQueueService persists and updates failed captures for retry', () async {
    SharedPreferences.setMockInitialValues({});
    final queue = OfflineQueueService();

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

  testWidgets('Worker login flow navigates to Capture, Verify, and Lots tabs', (tester) async {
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
      if (request.url.path == '/api/v1/catalogue/sections') {
        return http.Response(jsonEncode([]), 200);
      }
      if (request.url.path == '/api/v1/batches') {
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
    expect(find.text('Lots'), findsOneWidget);
  });

  testWidgets('VerificationScreen highlights extracted lines and confirms Bon', (tester) async {
    bool confirmedCalled = false;
    final mockClient = MockClient((request) async {
      if (request.url.path == '/api/v1/catalogue/sections') {
        return http.Response(
          jsonEncode([{'id': 1, 'code': 'ABAT', 'name': 'Abattage'}]),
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
    const doc = DocumentDetailModel(
      id: 'doc1',
      documentNumber: 'BON-2026-0001',
      sectionId: 1,
      status: 'needs_correction',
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
      ],
      duplicateWarnings: [],
    );

    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: VerificationScreen(
            apiClient: api,
            document: doc,
            onDocumentUpdated: (_) {},
            onDocumentConfirmed: (_) {},
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('ART-102'), findsOneWidget);
    await tester.tap(find.byKey(const Key('confirm_bon_button')));
    await tester.pumpAndSettle();
    expect(confirmedCalled, isTrue);
  });
}
