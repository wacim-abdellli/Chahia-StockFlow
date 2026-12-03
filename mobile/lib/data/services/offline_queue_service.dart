import 'dart:convert';
import 'dart:typed_data';

import 'package:shared_preferences/shared_preferences.dart';
import 'package:uuid/uuid.dart';

import '../models/stockflow_models.dart';

/// Persists captured Bon images locally so weak warehouse Wi-Fi never loses documents.
class OfflineQueueService {
  OfflineQueueService({SharedPreferences? prefs}) : _prefs = prefs;

  static const _storageKey = 'chahia_offline_bon_queue_v1';
  final Uuid _uuid = const Uuid();
  SharedPreferences? _prefs;

  Future<SharedPreferences> _getPrefs() async {
    return _prefs ??= await SharedPreferences.getInstance();
  }

  Future<List<QueuedBonItem>> listQueue() async {
    final prefs = await _getPrefs();
    final raw = prefs.getString(_storageKey);
    if (raw == null || raw.isEmpty) return [];
    final decoded = jsonDecode(raw) as List<dynamic>;
    return decoded
        .map((e) => QueuedBonItem.fromJson(e as Map<String, dynamic>))
        .toList();
  }

  Future<QueuedBonItem> enqueueCapture({
    required Uint8List imageBytes,
    required String filename,
  }) async {
    final items = await listQueue();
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
      items[idx] = updated;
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
