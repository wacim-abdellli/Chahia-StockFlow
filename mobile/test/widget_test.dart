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
import 'package:chahia_stockflow/ui/core/theme.dart';
import 'package:chahia_stockflow/ui/features/auth/login_screen.dart';
import 'package:chahia_stockflow/ui/features/batches/batches_screen.dart';
import 'package:chahia_stockflow/ui/features/capture/capture_screen.dart';
import 'package:chahia_stockflow/ui/features/documents/documents_screen.dart';
import 'package:chahia_stockflow/ui/features/verification/verification_screen.dart';

// Minimal valid 1x1 PNG bytes for Image.memory in widget tests.
final Uint8List _samplePng = Uint8List.fromList([
  0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A,
  0x00, 0x00, 0x00, 0x0D, 0x49, 0x48, 0x44, 0x52,
  0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00, 0x01,
  0x08, 0x06, 0x00, 0x00, 0x00, 0x1F, 0x15, 0xC4,
  0x89, 0x00, 0x00, 0x00, 0x0A, 0x49, 0x44, 0x41,
  0x54, 0x78, 0x9C, 0x63, 0x00, 0x01, 0x00, 0x00,
  0x05, 0x00, 0x01, 0x0D, 0x0A, 0x2D, 0xB4, 0x00,
  0x00, 0x00, 0x00, 0x49, 0x45, 0x4E, 0x44, 0xAE,
  0x42, 0x60, 0x82,
]);

http.Response _jsonResp(Object data, [int statusCode = 200]) {
  return http.Response.bytes(
    utf8.encode(jsonEncode(data)),
    statusCode,
    headers: {'content-type': 'application/json; charset=utf-8'},
  );
}

Map<String, dynamic> _docJson({
  String id = 'doc-1',
  String number = 'BON-20261203-0001',
  String status = 'needs_correction',
  int? sectionId,
  String? paperBonNumber,
  String? bonDate,
  bool? hasSignature = false,
  int version = 1,
  String? latestReturnComment,
  List<Map<String, dynamic>>? lines,
}) {
  return {
    'id': id,
    'document_number': number,
    'status': status,
    'section_id': sectionId,
    'paper_bon_number': paperBonNumber,
    'bon_date': bonDate,
    'has_signature': hasSignature,
    'version': version,
    'submitted_by': 'u-1',
    'submitted_at': '2026-12-03T10:00:00Z',
    'latest_return_comment': latestReturnComment,
    'lines': lines ??
        [
          {
            'id': 'line-1',
            'line_index': 1,
            'entered_article_code': null,
            'raw_ocr_code': 'GANTS',
            'raw_ocr_designation': 'Gants bleus',
            'raw_ocr_qty': '2',
            'quantity': 2.0,
            'quantity_requested': 3.0,
            'unit': 'PCS',
            'lot_number': null,
            'ocr_confidence': 0.85,
            'needs_review': true,
            'is_confirmed': false,
          },
        ],
    'attachments': [
      {'kind': 'original', 'mime_type': 'image/png'}
    ],
    'duplicate_warnings': [],
  };
}

Map<String, dynamic> _batchJson({
  String id = 'batch-1',
  String code = 'BATCH-20261203-01',
  String title = 'Lot Test',
  String status = 'open',
  int targetCount = 40,
  int totalDocuments = 1,
}) {
  return {
    'id': id,
    'batch_code': code,
    'title': title,
    'status': status,
    'target_count': targetCount,
    'document_count': totalDocuments,
    'registered_count': 0,
    'created_at': '2026-12-03T10:00:00Z',
  };
}

void main() {
  setUp(() {
    SharedPreferences.setMockInitialValues({});
  });

  testWidgets('Login screen server dialog opens, saves, and disposes cleanly',
      (tester) async {
    final mockClient = MockClient((req) async {
      if (req.url.path == '/api/v1/health') {
        return _jsonResp({'status': 'ok'});
      }
      return _jsonResp({}, 404);
    });
    final api = StockFlowApiClient(
      baseUrl: 'http://127.0.0.1:8000',
      httpClient: mockClient,
    );
    final repo = StockFlowRepository(
      apiClient: api,
      queueService: OfflineQueueService(),
    );

    await tester.pumpWidget(MaterialApp(
      theme: StockFlowTheme.buildTheme(),
      home: LoginScreen(
        repository: repo,
        onAuthenticated: (_) {},
      ),
    ));

    await tester.tap(find.textContaining('Serveur :'));
    await tester.pumpAndSettle();

    expect(find.text('Adresse du serveur'), findsOneWidget);
    await tester.enterText(find.byType(TextField).last, 'http://10.0.0.5:8000');
    await tester.tap(find.text('Tester'));
    await tester.pumpAndSettle();
    expect(find.text('Connexion OK'), findsOneWidget);

    await tester.tap(find.text('Enregistrer'));
    await tester.pumpAndSettle();
    expect(api.baseUrl, 'http://10.0.0.5:8000');
    expect(tester.takeException(), isNull);
  });

  testWidgets('Full shell does not trigger infinite API polling loops',
      (tester) async {
    int batchesHits = 0;
    int docsHits = 0;

    final mockClient = MockClient((req) async {
      if (req.url.path == '/api/v1/auth/me') {
        return _jsonResp({
          'id': 'u-1',
          'username': 'worker',
          'full_name': 'Magasinier 1',
          'role_name': 'worker',
          'is_active': true,
        });
      }
      if (req.url.path == '/api/v1/batches') {
        batchesHits++;
        return _jsonResp([_batchJson()]);
      }
      if (req.url.path == '/api/v1/documents') {
        docsHits++;
        return _jsonResp([]);
      }
      return _jsonResp([]);
    });

    SharedPreferences.setMockInitialValues({'chahia_auth_token_v1': 'tok'});
    final api = StockFlowApiClient(
      baseUrl: 'http://127.0.0.1:8000',
      httpClient: mockClient,
    );
    final repo = StockFlowRepository(
      apiClient: api,
      queueService: OfflineQueueService(),
    );
    await repo.initializeConfig();

    await tester.pumpWidget(StockFlowApp(repository: repo));
    await tester.pumpAndSettle(const Duration(milliseconds: 200));

    // Switch across tabs multiple times without mutations.
    await tester.tap(find.text('Mes Bons'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Lots'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Scanner'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Mes Bons'));
    await tester.pumpAndSettle();

    expect(batchesHits, lessThanOrEqualTo(2));
    expect(docsHits, lessThanOrEqualTo(2));
    expect(tester.takeException(), isNull);
  });

  testWidgets('Capture screen retries queued failed Bon cleanly',
      (tester) async {
    bool serverHealthy = false;
    final mockClient = MockClient((req) async {
      if (!serverHealthy) throw Exception('Connection refused');
      if (req.url.path == '/api/v1/documents') {
        return _jsonResp({'document': _docJson()}, 201);
      }
      return _jsonResp({});
    });

    final api = StockFlowApiClient(
      baseUrl: 'http://127.0.0.1:8000',
      httpClient: mockClient,
    );
    final queue = OfflineQueueService();
    final repo = StockFlowRepository(apiClient: api, queueService: queue);

    await repo.captureAndUploadOrQueue(
      imageBytes: _samplePng,
      filename: 'bon_test.png',
    );
    expect((await queue.listQueue()).length, 1);

    DocumentDetailModel? opened;
    await tester.pumpWidget(MaterialApp(
      theme: StockFlowTheme.buildTheme(),
      home: Scaffold(
        body: CaptureScreen(
          repository: repo,
          activeBatch: null,
          onDocumentUploaded: (d, [_]) => opened = d,
          onNavigateToBatches: () {},
        ),
      ),
    ));
    await tester.pumpAndSettle();

    expect(find.text('En attente (1)'), findsOneWidget);
    serverHealthy = true;
    await tester.tap(find.text('Tout envoyer'));
    await tester.pumpAndSettle();

    expect(opened, isNotNull);
    expect(opened!.id, 'doc-1');
  });

  testWidgets('Verification edits line, rotates 90 deg, and confirms into batch',
      (tester) async {
    tester.view.physicalSize = const Size(1080, 2340);
    tester.view.devicePixelRatio = 2.5;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    var currentDoc = _docJson();
    bool confirmedCalled = false;
    bool attachedToBatch = false;
    bool rotated90Called = false;

    final mockClient = MockClient((req) async {
      final path = req.url.path;
      if (path == '/api/v1/catalogue/sections') {
        return _jsonResp([
          {'id': 1, 'code': 'EMB', 'name': 'Emballage', 'is_active': true},
        ]);
      }
      if (path == '/api/v1/catalogue/articles') {
        return _jsonResp([
          {
            'id': 'art-10',
            'code': 'ART-010',
            'designation': 'Gants Nitrile Bleus',
            'unit': 'PCS',
          }
        ]);
      }
      if (path == '/api/v1/documents/doc-1/image/original') {
        return http.Response.bytes(_samplePng, 200);
      }
      if (path == '/api/v1/documents/doc-1/reprocess') {
        if (req.url.queryParameters['rotate_deg'] == '90') {
          rotated90Called = true;
        }
        currentDoc = _docJson(sectionId: 1, version: 2);
        return _jsonResp(currentDoc);
      }
      if (path == '/api/v1/documents/doc-1/lines/line-1' &&
          req.method == 'PATCH') {
        currentDoc = _docJson(
          sectionId: 1,
          version: 3,
          lines: [
            {
              'id': 'line-1',
              'line_index': 1,
              'entered_article_code': 'ART-010',
              'raw_ocr_code': 'GANTS',
              'raw_ocr_designation': 'Gants Nitrile Bleus',
              'raw_ocr_qty': '2',
              'quantity': 2.5,
              'quantity_requested': 3.0,
              'unit': 'PCS',
              'lot_number': 'L-42',
              'ocr_confidence': 0.9,
              'needs_review': false,
              'is_confirmed': false,
            }
          ],
        );
        return _jsonResp(currentDoc);
      }
      if (path == '/api/v1/documents/doc-1/confirm') {
        confirmedCalled = true;
        currentDoc = _docJson(
          status: 'verified',
          sectionId: 1,
          version: 4,
          lines: currentDoc['lines'] as List<Map<String, dynamic>>,
        );
        return _jsonResp(currentDoc);
      }
      if (path == '/api/v1/batches/batch-1/documents') {
        attachedToBatch = true;
        return _jsonResp(_batchJson(totalDocuments: 2));
      }
      if (path == '/api/v1/documents/doc-1') {
        return _jsonResp(currentDoc);
      }
      return _jsonResp({});
    });

    final api = StockFlowApiClient(
      baseUrl: 'http://127.0.0.1:8000',
      httpClient: mockClient,
    );
    var docModel = DocumentDetailModel.fromJson(currentDoc);
    final batchModel = BatchSummaryModel.fromJson(_batchJson());

    await tester.pumpWidget(MaterialApp(
      theme: StockFlowTheme.buildTheme(),
      home: Scaffold(
        body: StatefulBuilder(
          builder: (_, setState) => VerificationScreen(
            apiClient: api,
            document: docModel,
            activeBatch: batchModel,
            initialImageBytes: _samplePng,
            initialImageDocId: 'doc-1',
            onDocumentUpdated: (u) => setState(() => docModel = u),
            onDocumentDeleted: (_) {},
            onBackToCapture: () {},
            onGoToDocuments: () {},
          ),
        ),
      ),
    ));
    await tester.pumpAndSettle();

    // Rotate 90 degrees button works cleanly.
    await tester.tap(find.text('Pivoter 90°'));
    await tester.pumpAndSettle();
    expect(rotated90Called, isTrue);

    // Tap line to edit with French comma decimal.
    await tester.ensureVisible(find.text('Gants bleus'));
    await tester.tap(find.text('Gants bleus'));
    await tester.pumpAndSettle();

    await tester.tap(find.text('Gants Nitrile Bleus'));
    await tester.pumpAndSettle();

    final qtyField = find.widgetWithText(TextField, 'Qté servie *');
    await tester.enterText(qtyField, '2,5');
    await tester.tap(find.text('Enregistrer'));
    await tester.pumpAndSettle();

    // Confirm & auto-attach to active batch.
    await tester.tap(find.text('Confirmer & ajouter au lot'));
    await tester.pumpAndSettle();

    expect(confirmedCalled, isTrue);
    expect(attachedToBatch, isTrue);
    expect(tester.takeException(), isNull);
  });

  testWidgets('Documents and Batches dialogs create and dispose safely',
      (tester) async {
    tester.view.physicalSize = const Size(1080, 2340);
    tester.view.devicePixelRatio = 2.5;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    final mockClient = MockClient((req) async {
      if (req.url.path == '/api/v1/documents') {
        return _jsonResp([
          {
            'id': 'doc-ret',
            'document_number': 'BON-2026-RET',
            'paper_bon_number': '991',
            'status': 'needs_correction',
            'submitted_by': 'u-1',
            'submitted_at': '2026-12-03T10:00:00Z',
            'line_count': 1,
            'needs_review_count': 1,
            'latest_return_comment': 'Corriger quantité SVP',
          }
        ]);
      }
      if (req.url.path == '/api/v1/batches' && req.method == 'GET') {
        return _jsonResp([_batchJson()]);
      }
      if (req.url.path == '/api/v1/batches' && req.method == 'POST') {
        return _jsonResp(_batchJson(id: 'batch-2', title: 'Lot Soir'), 201);
      }
      return _jsonResp({});
    });

    final api = StockFlowApiClient(
      baseUrl: 'http://127.0.0.1:8000',
      httpClient: mockClient,
    );

    await tester.pumpWidget(MaterialApp(
      theme: StockFlowTheme.buildTheme(),
      home: Scaffold(
        body: Column(
          children: [
            Expanded(
              child: DocumentsScreen(
                apiClient: api,
                onSelectDocument: (_) {},
              ),
            ),
            Expanded(
              child: BatchesScreen(
                apiClient: api,
                activeBatchId: 'batch-1',
              ),
            ),
          ],
        ),
      ),
    ));
    await tester.pumpAndSettle();

    expect(find.text('Bon n° 991'), findsOneWidget);
    expect(find.text('Chef : Corriger quantité SVP'), findsOneWidget);

    await tester.tap(find.text('Nouveau lot'));
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField).first, 'Lot Soir');
    await tester.tap(find.text('Créer'));
    await tester.pumpAndSettle();

    expect(tester.takeException(), isNull);
  });
}
