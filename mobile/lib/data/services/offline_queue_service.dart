import 'dart:convert';
import 'dart:typed_data';

import 'package:shared_preferences/shared_preferences.dart';
import 'package:uuid/uuid.dart';

import '../models/stockflow_models.dart';

/// Persists offline Bon queue (scoped per user), active batch selection, and server URL.
class OfflineQueueService {
  OfflineQueueService({SharedPreferences? prefs}) : _prefs = prefs;

  static const _queuePrefix = 'chahia_offline_bon_queue_v2';
  static const _serverUrlKey = 'chahia_api_base_url_v1';
  static const _activeBatchKey = 'chahia_active_batch_id_v1';
  static const _tokenKey = 'chahia_auth_token_v1';
  static const int maxPendingItems = 25;

  final Uuid _uuid = const Uuid();
  SharedPreferences? _prefs;
  String _scope = 'default';

  void setUserScope(String? username) {
    _scope = (username != null && username.isNotEmpty) ? username : 'default';
  }

  String get _storageKey => '$_queuePrefix:$_scope';

  Future<SharedPreferences> _getPrefs() async {
    return _prefs ??= await SharedPreferences.getInstance();
  }

  Future<String?> loadSavedServerUrl() async {
    final prefs = await _getPrefs();
    return prefs.getString(_serverUrlKey);
  }

  Future<void> saveServerUrl(String url) async {
    final prefs = await _getPrefs();
    await prefs.setString(_serverUrlKey, url.trim());
  }

  Future<String?> loadSavedToken() async {
    final prefs = await _getPrefs();
    return prefs.getString(_tokenKey);
  }

  Future<void> saveToken(String? token) async {
    final prefs = await _getPrefs();
    if (token == null || token.isEmpty) {
      await prefs.remove(_tokenKey);
    } else {
      await prefs.setString(_tokenKey, token);
    }
  }

  Future<String?> loadActiveBatchId() async {
    final prefs = await _getPrefs();
    return prefs.getString('$_activeBatchKey:$_scope');
  }

  Future<void> saveActiveBatchId(String? batchId) async {
    final prefs = await _getPrefs();
    if (batchId == null || batchId.isEmpty) {
      await prefs.remove('$_activeBatchKey:$_scope');
    } else {
      await prefs.setString('$_activeBatchKey:$_scope', batchId);
    }
  }

  Future<List<QueuedBonItem>> listQueue() async {
    final prefs = await _getPrefs();
    final raw = prefs.getString(_storageKey);
    if (raw == null || raw.isEmpty) return [];
    try {
      final decoded = jsonDecode(raw) as List<dynamic>;
      final items = decoded
          .map((e) => QueuedBonItem.fromJson(e as Map<String, dynamic>))
          .toList();
      // Recover items left in 'uploading' by an unexpected crash/kill
      bool changed = false;
      for (var i = 0; i < items.length; i++) {
        if (items[i].status == 'uploading') {
          items[i] = items[i].copyWith(
            status: 'failed',
            lastError: 'Envoi interrompu — appuyez pour réessayer',
          );
          changed = true;
        }
      }
      if (changed) {
        await _save(items);
      }
      return items;
    } catch (_) {
      await prefs.remove(_storageKey);
      return [];
    }
  }

  Future<QueuedBonItem> enqueueCapture({
    required Uint8List imageBytes,
    required String filename,
  }) async {
    final items = await listQueue();
    final pendingCount = items.where((e) => e.status != 'uploaded').length;
    if (pendingCount >= maxPendingItems) {
      throw StateError(
        'File hors-ligne pleine ($maxPendingItems Bons). Synchronisez avant d’ajouter.',
      );
    }
    final item = QueuedBonItem(
      idempotencyKey: _uuid.v4(),
      filename: filename,
      imageBase64: base64Encode(imageBytes),
      status: 'pending',
      createdAtIso: DateTime.now().toUtc().toIso8601String(),
    );
    items.insert(0, item);
    await _save(items);
    return item;
  }

  Future<void> updateItem(QueuedBonItem updated) async {
    final items = await listQueue();
    final idx = items.indexWhere((e) => e.idempotencyKey == updated.idempotencyKey);
    if (idx != -1) {
      // Drop Base64 payload once uploaded so SharedPreferences stays tiny
      items[idx] = updated.status == 'uploaded'
          ? updated.copyWith(imageBase64: '', clearLastError: true)
          : updated;
      // Keep at most 5 recent uploaded confirmations
      int uploadedSeen = 0;
      items.removeWhere((item) {
        if (item.status == 'uploaded') {
          uploadedSeen++;
          return uploadedSeen > 5;
        }
        return false;
      });
      await _save(items);
    }
  }

  Future<void> removeUploaded(String idempotencyKey) async {
    final items = await listQueue();
    items.removeWhere((e) => e.idempotencyKey == idempotencyKey);
    await _save(items);
  }

  Future<void> _save(List<QueuedBonItem> items) async {
    final prefs = await _getPrefs();
    await prefs.setString(
      _storageKey,
      jsonEncode(items.map((e) => e.toJson()).toList()),
    );
  }
}
