import 'dart:convert';
import 'dart:typed_data';

import 'package:http/http.dart' as http;

import '../models/stockflow_models.dart';

class ApiException implements Exception {
  ApiException(this.statusCode, this.message);

  final int statusCode;
  final String message;

  @override
  String toString() => 'ApiException($statusCode): $message';
}

/// Stateless REST client communicating with the FastAPI StockFlow backend.
class StockFlowApiClient {
  StockFlowApiClient({
    required this.baseUrl,
    http.Client? httpClient,
  }) : _client = httpClient ?? http.Client();

  final String baseUrl;
  final http.Client _client;
  String? _token;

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

  Future<String> login(String username, String password) async {
    final uri = Uri.parse('$baseUrl/api/v1/auth/login');
    final resp = await _client.post(
      uri,
      headers: _headers(),
      body: jsonEncode({'username': username, 'password': password}),
    );
    final body = _decodeJson(resp);
    final accessToken = body['access_token'] as String?;
    if (accessToken == null || accessToken.isEmpty) {
      throw ApiException(500, 'Missing access_token in response');
    }
    _token = accessToken;
    return accessToken;
  }

  Future<UserProfile> getCurrentUser() async {
    final resp = await _client.get(
      Uri.parse('$baseUrl/api/v1/auth/me'),
      headers: _headers(jsonBody: false),
    );
    return UserProfile.fromJson(_decodeJson(resp));
  }

  Future<List<SectionModel>> listSections() async {
    final resp = await _client.get(
      Uri.parse('$baseUrl/api/v1/catalogue/sections'),
      headers: _headers(jsonBody: false),
    );
    final list = _decodeJsonList(resp);
    return list
        .map((e) => SectionModel.fromJson(e as Map<String, dynamic>))
        .toList();
  }

  Future<List<ArticleModel>> searchArticles(String query) async {
    final uri = Uri.parse(
      '$baseUrl/api/v1/catalogue/articles?q=${Uri.encodeQueryComponent(query)}&limit=20',
    );
    final resp = await _client.get(uri, headers: _headers(jsonBody: false));
    final list = _decodeJsonList(resp);
    return list
        .map((e) => ArticleModel.fromJson(e as Map<String, dynamic>))
        .toList();
  }

  Future<List<ArticleModel>> matchArticleCandidates({
    String? code,
    String? designation,
  }) async {
    final params = <String, String>{'limit': '5'};
    if (code != null && code.isNotEmpty) params['code'] = code;
    if (designation != null && designation.isNotEmpty) {
      params['designation'] = designation;
    }
    final uri = Uri.parse('$baseUrl/api/v1/catalogue/match')
        .replace(queryParameters: params);
    final resp = await _client.get(uri, headers: _headers(jsonBody: false));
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
  }) async {
    final request =
        http.MultipartRequest('POST', Uri.parse('$baseUrl/api/v1/documents'));
    if (_token != null && _token!.isNotEmpty) {
      request.headers['Authorization'] = 'Bearer $_token';
    }
    request.headers['Idempotency-Key'] = idempotencyKey;
    request.files.add(
      http.MultipartFile.fromBytes('file', bytes, filename: filename),
    );

    final streamed = await _client.send(request);
    final resp = await http.Response.fromStream(streamed);
    final jsonMap = _decodeJson(resp);
    return DocumentDetailModel.fromJson(
      jsonMap['document'] as Map<String, dynamic>,
    );
  }

  Future<DocumentDetailModel> getDocument(String documentId) async {
    final resp = await _client.get(
      Uri.parse('$baseUrl/api/v1/documents/$documentId'),
      headers: _headers(jsonBody: false),
    );
    return DocumentDetailModel.fromJson(_decodeJson(resp));
  }

  Future<List<DocumentDetailModel>> listPendingDocuments() async {
    final resp = await _client.get(
      Uri.parse('$baseUrl/api/v1/documents?limit=50'),
      headers: _headers(jsonBody: false),
    );
    final items = _decodeJsonList(resp);
    return items
        .map((e) => DocumentDetailModel.fromJson(e as Map<String, dynamic>))
        .toList();
  }

  Future<DocumentDetailModel> updateHeader({
    required String documentId,
    int? sectionId,
    String? paperBonNumber,
  }) async {
    final resp = await _client.patch(
      Uri.parse('$baseUrl/api/v1/documents/$documentId'),
      headers: _headers(),
      body: jsonEncode({
        'section_id': ?sectionId,
        'paper_bon_number': ?paperBonNumber,
        'reason': 'worker_mobile_verification',
      }),
    );
    return DocumentDetailModel.fromJson(_decodeJson(resp));
  }

  Future<DocumentDetailModel> correctLine({
    required String documentId,
    required String lineId,
    String? articleCode,
    String? quantity,
    String? unit,
  }) async {
    final resp = await _client.patch(
      Uri.parse('$baseUrl/api/v1/documents/$documentId/lines/$lineId'),
      headers: _headers(),
      body: jsonEncode({
        'article_code': ?articleCode,
        'quantity': ?quantity,
        'unit': ?unit,
        'reason': 'worker_mobile_correction',
      }),
    );
    return DocumentDetailModel.fromJson(_decodeJson(resp));
  }

  Future<DocumentDetailModel> addLine({
    required String documentId,
    required String articleCode,
    required String quantity,
    String? unit,
  }) async {
    final resp = await _client.post(
      Uri.parse('$baseUrl/api/v1/documents/$documentId/lines'),
      headers: _headers(),
      body: jsonEncode({
        'article_code': articleCode,
        'quantity': quantity,
        if (unit != null && unit.isNotEmpty) 'unit': unit,
      }),
    );
    return DocumentDetailModel.fromJson(_decodeJson(resp));
  }

  Future<DocumentDetailModel> confirmDocument(String documentId) async {
    final resp = await _client.post(
      Uri.parse('$baseUrl/api/v1/documents/$documentId/confirm'),
      headers: _headers(),
    );
    return DocumentDetailModel.fromJson(_decodeJson(resp));
  }

  Future<List<BatchSummaryModel>> listBatches() async {
    final resp = await _client.get(
      Uri.parse('$baseUrl/api/v1/batches'),
      headers: _headers(jsonBody: false),
    );
    final items = _decodeJsonList(resp);
    return items
        .map((e) => BatchSummaryModel.fromJson(e as Map<String, dynamic>))
        .toList();
  }

  Future<BatchSummaryModel> createBatch(String title) async {
    final resp = await _client.post(
      Uri.parse('$baseUrl/api/v1/batches'),
      headers: _headers(),
      body: jsonEncode({'title': title, 'target_count': 40}),
    );
    return BatchSummaryModel.fromJson(_decodeJson(resp));
  }

  Future<BatchSummaryModel> addDocumentToBatch({
    required String batchId,
    required String documentId,
  }) async {
    final resp = await _client.post(
      Uri.parse('$baseUrl/api/v1/batches/$batchId/documents'),
      headers: _headers(),
      body: jsonEncode({'document_id': documentId}),
    );
    final detail = _decodeJson(resp);
    final batch = BatchSummaryModel.fromJson(
      detail['batch'] as Map<String, dynamic>,
    );
    final counts = detail['counts'] as Map<String, dynamic>;
    final contributors = (detail['contributor_usernames'] as List<dynamic>? ?? [])
        .map((e) => e.toString())
        .toList();
    return BatchSummaryModel(
      id: batch.id,
      batchCode: batch.batchCode,
      title: batch.title,
      status: batch.status,
      targetCount: batch.targetCount,
      totalDocuments: counts['total'] as int? ?? 0,
      contributors: contributors,
    );
  }

  Future<void> submitBatch(String batchId) async {
    final resp = await _client.post(
      Uri.parse('$baseUrl/api/v1/batches/$batchId/submit'),
      headers: _headers(),
    );
    _decodeJson(resp);
  }

  Map<String, dynamic> _decodeJson(http.Response resp) {
    if (resp.statusCode < 200 || resp.statusCode >= 300) {
      String msg = resp.reasonPhrase ?? 'Request failed';
      try {
        final decoded = jsonDecode(resp.body) as Map<String, dynamic>;
        if (decoded['detail'] != null) msg = decoded['detail'].toString();
      } catch (_) {}
      throw ApiException(resp.statusCode, msg);
    }
    return jsonDecode(resp.body) as Map<String, dynamic>;
  }

  List<dynamic> _decodeJsonList(http.Response resp) {
    if (resp.statusCode < 200 || resp.statusCode >= 300) {
      throw ApiException(resp.statusCode, resp.reasonPhrase ?? 'Request failed');
    }
    return jsonDecode(resp.body) as List<dynamic>;
  }
}
