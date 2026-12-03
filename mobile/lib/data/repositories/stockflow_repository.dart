import 'dart:convert';
import 'dart:typed_data';

import '../models/stockflow_models.dart';
import '../services/offline_queue_service.dart';
import '../services/stockflow_api_client.dart';

/// Repository coordinating API calls, session state, and offline Bon queue retries.
class StockFlowRepository {
  StockFlowRepository({
    required this.apiClient,
    required this.queueService,
  });

  final StockFlowApiClient apiClient;
  final OfflineQueueService queueService;

  Future<void> initializeConfig({String? fallbackBaseUrl}) async {
    final savedUrl = await queueService.loadSavedServerUrl();
    if (savedUrl != null && savedUrl.isNotEmpty) {
      apiClient.setBaseUrl(savedUrl);
    } else if (fallbackBaseUrl != null && fallbackBaseUrl.isNotEmpty) {
      apiClient.setBaseUrl(fallbackBaseUrl);
    }
  }

  Future<UserProfile?> tryRestoreSession() async {
    final token = await queueService.loadSavedToken();
    if (token == null || token.isEmpty) return null;
    apiClient.setToken(token);
    try {
      final profile = await apiClient.getCurrentUser();
      queueService.setUserScope(profile.username);
      return profile;
    } catch (_) {
      apiClient.setToken(null);
      await queueService.saveToken(null);
      return null;
    }
  }

  Future<UserProfile> login(String username, String password) async {
    final token = await apiClient.login(username, password);
    await queueService.saveToken(token);
    final profile = await apiClient.getCurrentUser();
    queueService.setUserScope(profile.username);
    return profile;
  }

  Future<void> logout() async {
    await apiClient.logout();
    await queueService.saveToken(null);
    queueService.setUserScope(null);
  }

  Future<(QueuedBonItem, DocumentDetailModel?)> captureAndUploadOrQueue({
    required Uint8List imageBytes,
    required String filename,
    bool runOcr = true,
    int rotateDeg = 0,
  }) async {
    final queued = await queueService.enqueueCapture(
      imageBytes: imageBytes,
      filename: filename,
    );
    try {
      await queueService.updateItem(queued.copyWith(status: 'uploading'));
      final doc = await apiClient.uploadBonImage(
        bytes: imageBytes,
        filename: filename,
        idempotencyKey: queued.idempotencyKey,
        runOcr: runOcr,
        rotateDeg: rotateDeg,
      );
      final done = queued.copyWith(
        status: 'uploaded',
        imageBase64: '',
        uploadedDocumentId: doc.id,
        clearLastError: true,
      );
      await queueService.updateItem(done);
      return (done, doc);
    } catch (err) {
      final failed = queued.copyWith(
        status: 'failed',
        lastError: err.toString(),
      );
      await queueService.updateItem(failed);
      return (failed, null);
    }
  }

  Future<DocumentDetailModel?> retryQueuedItem(QueuedBonItem item) async {
    if (item.imageBase64.isEmpty) {
      if (item.uploadedDocumentId != null) {
        return apiClient.getDocument(item.uploadedDocumentId!);
      }
      await queueService.removeUploaded(item.idempotencyKey);
      return null;
    }
    final bytes = Uint8List.fromList(base64Decode(item.imageBase64));
    await queueService.updateItem(
      item.copyWith(status: 'uploading', clearLastError: true),
    );
    try {
      final doc = await apiClient.uploadBonImage(
        bytes: bytes,
        filename: item.filename,
        idempotencyKey: item.idempotencyKey,
      );
      await queueService.updateItem(
        item.copyWith(
          status: 'uploaded',
          imageBase64: '',
          uploadedDocumentId: doc.id,
          clearLastError: true,
        ),
      );
      return doc;
    } catch (err) {
      await queueService.updateItem(
        item.copyWith(status: 'failed', lastError: err.toString()),
      );
      return null;
    }
  }
}
