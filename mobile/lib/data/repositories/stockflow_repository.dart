import 'dart:convert';
import 'dart:typed_data';

import '../models/stockflow_models.dart';
import '../services/offline_queue_service.dart';
import '../services/stockflow_api_client.dart';

/// Repository coordinating API calls and offline Bon capture queue retries.
class StockFlowRepository {
  StockFlowRepository({
    required this.apiClient,
    required this.queueService,
  });

  final StockFlowApiClient apiClient;
  final OfflineQueueService queueService;

  Future<UserProfile> login(String username, String password) async {
    await apiClient.login(username, password);
    return apiClient.getCurrentUser();
  }

  Future<(QueuedBonItem, DocumentDetailModel?)> captureAndUploadOrQueue({
    required Uint8List imageBytes,
    required String filename,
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
      );
      final done = queued.copyWith(
        status: 'uploaded',
        uploadedDocumentId: doc.id,
        lastError: null,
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
    final bytes = Uint8List.fromList(base64Decode(item.imageBase64));
    await queueService.updateItem(item.copyWith(status: 'uploading'));
    try {
      final doc = await apiClient.uploadBonImage(
        bytes: bytes,
        filename: item.filename,
        idempotencyKey: item.idempotencyKey,
      );
      await queueService.updateItem(
        item.copyWith(
          status: 'uploaded',
          uploadedDocumentId: doc.id,
          lastError: null,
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
