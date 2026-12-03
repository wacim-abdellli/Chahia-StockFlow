import 'dart:convert';
import 'dart:typed_data';

import 'package:http/http.dart' as http;

import '../models/stockflow_models.dart';

class ApiException implements Exception {
  ApiException(this.statusCode, this.message);

  final int statusCode;
  final String message;

  @override
  String toString() => message;
}

/// Stateless REST client communicating with the FastAPI StockFlow backend.
class StockFlowApiClient {
  StockFlowApiClient({
    required String baseUrl,
    http.Client? httpClient,
    this.onUnauthorized,
  })  : _baseUrl = _normalizeUrl(baseUrl),
        _client = httpClient ?? http.Client();

  String _baseUrl;
  final http.Client _client;
  String? _token;
  void Function()? onUnauthorized;

  static const Duration _standardTimeout = Duration(seconds: 20);
  static const Duration _ocrTimeout = Duration(seconds: 90);

  String get baseUrl => _baseUrl;

  void setBaseUrl(String url) {
    _baseUrl = _normalizeUrl(url);
  }

  static String _normalizeUrl(String url) {
    var trimmed = url.trim();
    while (trimmed.endsWith('/')) {
      trimmed = trimmed.substring(0, trimmed.length - 1);
    }
    return trimmed;
  }

  void setToken(String? token) {
    _token = token;
  }

  String? get token => _token;

  Map<String, String> _headers({bool jsonBody = true}) {
    final headers = <String, String>{};
    if (jsonBody) {
      headers['Content-Type'] = 'application/json';
    }
    if (_token != null && _token!.isNotEmpty) {
      headers['Authorization'] = 'Bearer $_token';
    }
    return headers;
  }

  Future<bool> checkHealth() async {
    final resp = await _client
        .get(Uri.parse('$_baseUrl/api/v1/health'))
        .timeout(const Duration(seconds: 6));
    return resp.statusCode == 200;
  }

  Future<String> login(String username, String password) async {
    final uri = Uri.parse('$_baseUrl/api/v1/auth/login');
    final resp = await _client
        .post(
          uri,
          headers: _headers(),
          body: jsonEncode({'username': username, 'password': password}),
        )
        .timeout(_standardTimeout);
    final body = _decodeJson(resp, triggerUnauthorizedCallback: false);
    final accessToken = body['access_token'] as String?;
    if (accessToken == null || accessToken.isEmpty) {
      throw ApiException(500, 'Jeton manquant dans la réponse');
    }
    _token = accessToken;
    return accessToken;
  }

  Future<void> logout() async {
    try {
      if (_token != null && _token!.isNotEmpty) {
        await _client
            .post(
              Uri.parse('$_baseUrl/api/v1/auth/logout'),
              headers: _headers(jsonBody: false),
            )
            .timeout(const Duration(seconds: 5));
      }
    } catch (_) {
      // Best-effort server revocation
    } finally {
      _token = null;
    }
  }

  Future<UserProfile> getCurrentUser() async {
    final resp = await _client
        .get(
          Uri.parse('$_baseUrl/api/v1/auth/me'),
          headers: _headers(jsonBody: false),
        )
        .timeout(_standardTimeout);
    return UserProfile.fromJson(_decodeJson(resp));
  }

  Future<List<SectionModel>> listSections() async {
    final resp = await _client
        .get(
          Uri.parse('$_baseUrl/api/v1/catalogue/sections'),
          headers: _headers(jsonBody: false),
        )
        .timeout(_standardTimeout);
    final list = _decodeJsonList(resp);
    return list
        .map((e) => SectionModel.fromJson(e as Map<String, dynamic>))
        .toList();
  }

  Future<List<ArticleModel>> searchArticles(String query) async {
    final uri = Uri.parse(
      '$_baseUrl/api/v1/catalogue/articles?q=${Uri.encodeQueryComponent(query)}&limit=25',
    );
    final resp = await _client
        .get(uri, headers: _headers(jsonBody: false))
        .timeout(_standardTimeout);
    final list = _decodeJsonList(resp);
    return list
        .map((e) => ArticleModel.fromJson(e as Map<String, dynamic>))
        .toList();
  }

  Future<List<ArticleModel>> matchArticleCandidates({
    String? code,
    String? designation,
  }) async {
    final params = <String, String>{'limit': '6'};
    if (code != null && code.isNotEmpty) params['code'] = code;
    if (designation != null && designation.isNotEmpty) {
      params['designation'] = designation;
    }
    final uri = Uri.parse('$_baseUrl/api/v1/catalogue/match')
        .replace(queryParameters: params);
    final resp = await _client
        .get(uri, headers: _headers(jsonBody: false))
        .timeout(_standardTimeout);
    final data = _decodeJson(resp);
    final candidates = data['candidates'] as List<dynamic>? ?? [];
    return candidates
        .map((c) => ArticleModel.fromJson(
            (c as Map<String, dynamic>)['article'] as Map<String, dynamic>))
        .toList();
  }

  Future<DocumentDetailModel> uploadBonImage({
    required Uint8List bytes,
    required String filename,
    required String idempotencyKey,
    bool runOcr = true,
    int rotateDeg = 0,
  }) async {
    final uri = Uri.parse('$_baseUrl/api/v1/documents').replace(
      queryParameters: {
        if (!runOcr) 'run_ocr': 'false',
        if (rotateDeg % 360 != 0) 'rotate_deg': '${rotateDeg % 360}',
      },
    );
    final request = http.MultipartRequest('POST', uri);
    if (_token != null && _token!.isNotEmpty) {
      request.headers['Authorization'] = 'Bearer $_token';
    }
    request.headers['Idempotency-Key'] = idempotencyKey;
    request.files.add(
      http.MultipartFile.fromBytes('file', bytes, filename: filename),
    );

    final streamed = await _client.send(request).timeout(_ocrTimeout);
    final resp = await http.Response.fromStream(streamed).timeout(_ocrTimeout);
    final jsonMap = _decodeJson(resp);
    return DocumentDetailModel.fromJson(
      jsonMap['document'] as Map<String, dynamic>,
    );
  }

  Future<DocumentDetailModel> getDocument(String documentId) async {
    final safeId = Uri.encodeComponent(documentId);
    final resp = await _client
        .get(
          Uri.parse('$_baseUrl/api/v1/documents/$safeId'),
          headers: _headers(jsonBody: false),
        )
        .timeout(_standardTimeout);
    return DocumentDetailModel.fromJson(_decodeJson(resp));
  }

  Future<Uint8List> fetchDocumentImage(
    String documentId, {
    String kind = 'original',
  }) async {
    final safeId = Uri.encodeComponent(documentId);
    final safeKind = Uri.encodeComponent(kind);
    final resp = await _client
        .get(
          Uri.parse('$_baseUrl/api/v1/documents/$safeId/image/$safeKind'),
          headers: _headers(jsonBody: false),
        )
        .timeout(_standardTimeout);
    if (resp.statusCode < 200 || resp.statusCode >= 300) {
      if (resp.statusCode == 401) onUnauthorized?.call();
      throw ApiException(resp.statusCode, 'Image indisponible');
    }
    return resp.bodyBytes;
  }

  Future<List<DocumentSummaryModel>> listDocuments({
    String? statusFilter,
    String? search,
    bool returnedOnly = false,
    int limit = 100,
  }) async {
    final params = <String, String>{'limit': '$limit'};
    if (statusFilter != null && statusFilter.isNotEmpty) {
      params['status'] = statusFilter;
    }
    if (search != null && search.trim().isNotEmpty) {
      params['search'] = search.trim();
    }
    if (returnedOnly) {
      params['returned_only'] = 'true';
    }
    final uri = Uri.parse('$_baseUrl/api/v1/documents')
        .replace(queryParameters: params);
    final resp = await _client
        .get(uri, headers: _headers(jsonBody: false))
        .timeout(_standardTimeout);
    final items = _decodeJsonList(resp);
    return items
        .map((e) => DocumentSummaryModel.fromJson(e as Map<String, dynamic>))
        .toList();
  }

  Future<DocumentDetailModel> updateHeader({
    required String documentId,
    int? sectionId,
    String? paperBonNumber,
    String? bonDate,
    bool? hasSignature,
  }) async {
    final safeId = Uri.encodeComponent(documentId);
    final resp = await _client
        .patch(
          Uri.parse('$_baseUrl/api/v1/documents/$safeId'),
          headers: _headers(),
          body: jsonEncode({
            'section_id': ?sectionId,
            'paper_bon_number': ?paperBonNumber,
            'bon_date': ?bonDate,
            'has_signature': ?hasSignature,
            'reason': 'worker_mobile_verification',
          }),
        )
        .timeout(_standardTimeout);
    return DocumentDetailModel.fromJson(_decodeJson(resp));
  }

  Future<DocumentDetailModel> correctLine({
    required String documentId,
    required String lineId,
    String? articleCode,
    String? quantity,
    String? quantityRequested,
    String? unit,
    String? lotNumber,
  }) async {
    final safeDocId = Uri.encodeComponent(documentId);
    final safeLineId = Uri.encodeComponent(lineId);
    final resp = await _client
        .patch(
          Uri.parse('$_baseUrl/api/v1/documents/$safeDocId/lines/$safeLineId'),
          headers: _headers(),
          body: jsonEncode({
            'article_code': ?articleCode,
            'quantity': ?quantity,
            'quantity_requested': ?quantityRequested,
            'unit': ?unit,
            'lot_number': ?lotNumber,
            'reason': 'worker_mobile_correction',
          }),
        )
        .timeout(_standardTimeout);
    return DocumentDetailModel.fromJson(_decodeJson(resp));
  }

  Future<DocumentDetailModel> addLine({
    required String documentId,
    required String articleCode,
    required String quantity,
    String? quantityRequested,
    String? unit,
    String? lotNumber,
  }) async {
    final safeId = Uri.encodeComponent(documentId);
    final resp = await _client
        .post(
          Uri.parse('$_baseUrl/api/v1/documents/$safeId/lines'),
          headers: _headers(),
          body: jsonEncode({
            'article_code': articleCode,
            'quantity': quantity,
            'quantity_requested': ?quantityRequested,
            if (unit != null && unit.isNotEmpty) 'unit': unit,
            if (lotNumber != null && lotNumber.isNotEmpty) 'lot_number': lotNumber,
          }),
        )
        .timeout(_standardTimeout);
    return DocumentDetailModel.fromJson(_decodeJson(resp));
  }

  Future<DocumentDetailModel> deleteLine({
    required String documentId,
    required String lineId,
  }) async {
    final safeDocId = Uri.encodeComponent(documentId);
    final safeLineId = Uri.encodeComponent(lineId);
    final resp = await _client
        .delete(
          Uri.parse('$_baseUrl/api/v1/documents/$safeDocId/lines/$safeLineId'),
          headers: _headers(jsonBody: false),
        )
        .timeout(_standardTimeout);
    return DocumentDetailModel.fromJson(_decodeJson(resp));
  }

  Future<DocumentDetailModel> reprocessOcr(
    String documentId, {
    int rotateDeg = 0,
  }) async {
    final safeId = Uri.encodeComponent(documentId);
    final uri = Uri.parse('$_baseUrl/api/v1/documents/$safeId/reprocess').replace(
      queryParameters: {
        if (rotateDeg % 360 != 0) 'rotate_deg': '${rotateDeg % 360}',
      },
    );
    final resp = await _client
        .post(uri, headers: _headers())
        .timeout(_ocrTimeout);
    return DocumentDetailModel.fromJson(_decodeJson(resp));
  }

  Future<DocumentDetailModel> confirmDocument(String documentId) async {
    final safeId = Uri.encodeComponent(documentId);
    final resp = await _client
        .post(
          Uri.parse('$_baseUrl/api/v1/documents/$safeId/confirm'),
          headers: _headers(),
        )
        .timeout(_standardTimeout);
    return DocumentDetailModel.fromJson(_decodeJson(resp));
  }

  Future<void> deleteDocument(String documentId) async {
    final safeId = Uri.encodeComponent(documentId);
    final resp = await _client
        .delete(
          Uri.parse('$_baseUrl/api/v1/documents/$safeId'),
          headers: _headers(jsonBody: false),
        )
        .timeout(_standardTimeout);
    _decodeJson(resp);
  }

  Future<List<BatchSummaryModel>> listBatches() async {
    final resp = await _client
        .get(
          Uri.parse('$_baseUrl/api/v1/batches'),
          headers: _headers(jsonBody: false),
        )
        .timeout(_standardTimeout);
    final items = _decodeJsonList(resp);
    return items
        .map((e) => BatchSummaryModel.fromJson(e as Map<String, dynamic>))
        .toList();
  }

  Future<BatchDetailModel> getBatchDetail(String batchId) async {
    final safeId = Uri.encodeComponent(batchId);
    final resp = await _client
        .get(
          Uri.parse('$_baseUrl/api/v1/batches/$safeId'),
          headers: _headers(jsonBody: false),
        )
        .timeout(_standardTimeout);
    return BatchDetailModel.fromJson(_decodeJson(resp));
  }

  Future<BatchSummaryModel> createBatch(String title, {int targetCount = 40}) async {
    final resp = await _client
        .post(
          Uri.parse('$_baseUrl/api/v1/batches'),
          headers: _headers(),
          body: jsonEncode({'title': title, 'target_count': targetCount}),
        )
        .timeout(_standardTimeout);
    return BatchSummaryModel.fromJson(_decodeJson(resp));
  }

  Future<BatchSummaryModel> addDocumentToBatch({
    required String batchId,
    required String documentId,
  }) async {
    final safeId = Uri.encodeComponent(batchId);
    final resp = await _client
        .post(
          Uri.parse('$_baseUrl/api/v1/batches/$safeId/documents'),
          headers: _headers(),
          body: jsonEncode({'document_id': documentId}),
        )
        .timeout(_standardTimeout);
    return BatchDetailModel.fromJson(_decodeJson(resp)).batch;
  }

  Future<BatchDetailModel> removeDocumentFromBatch({
    required String batchId,
    required String documentId,
  }) async {
    final safeBatchId = Uri.encodeComponent(batchId);
    final safeDocId = Uri.encodeComponent(documentId);
    final resp = await _client
        .delete(
          Uri.parse('$_baseUrl/api/v1/batches/$safeBatchId/documents/$safeDocId'),
          headers: _headers(jsonBody: false),
        )
        .timeout(_standardTimeout);
    return BatchDetailModel.fromJson(_decodeJson(resp));
  }

  Future<void> submitBatch(String batchId) async {
    final safeId = Uri.encodeComponent(batchId);
    final resp = await _client
        .post(
          Uri.parse('$_baseUrl/api/v1/batches/$safeId/submit'),
          headers: _headers(),
        )
        .timeout(_standardTimeout);
    _decodeJson(resp);
  }

  String _extractErrorMessage(http.Response resp) {
    String msg = resp.reasonPhrase ?? 'Erreur serveur (${resp.statusCode})';
    try {
      final rawText = utf8.decode(resp.bodyBytes);
      final decoded = jsonDecode(rawText);
      if (decoded is Map<String, dynamic> && decoded['detail'] != null) {
        final detail = decoded['detail'];
        if (detail is String) {
          msg = detail;
        } else if (detail is List) {
          msg = detail
              .map((item) => item is Map && item['msg'] != null ? item['msg'].toString() : item.toString())
              .join(' • ');
        } else {
          msg = detail.toString();
        }
      }
    } catch (_) {}
    return msg;
  }

  Map<String, dynamic> _decodeJson(
    http.Response resp, {
    bool triggerUnauthorizedCallback = true,
  }) {
    if (resp.statusCode < 200 || resp.statusCode >= 300) {
      if (resp.statusCode == 401 && triggerUnauthorizedCallback) {
        onUnauthorized?.call();
      }
      throw ApiException(resp.statusCode, _extractErrorMessage(resp));
    }
    if (resp.bodyBytes.isEmpty) return {};
    final text = utf8.decode(resp.bodyBytes);
    final decoded = jsonDecode(text);
    return decoded is Map<String, dynamic> ? decoded : <String, dynamic>{};
  }

  List<dynamic> _decodeJsonList(http.Response resp) {
    if (resp.statusCode < 200 || resp.statusCode >= 300) {
      if (resp.statusCode == 401) {
        onUnauthorized?.call();
      }
      throw ApiException(resp.statusCode, _extractErrorMessage(resp));
    }
    if (resp.bodyBytes.isEmpty) return [];
    final text = utf8.decode(resp.bodyBytes);
    return jsonDecode(text) as List<dynamic>;
  }

  void dispose() {
    _client.close();
  }
}
