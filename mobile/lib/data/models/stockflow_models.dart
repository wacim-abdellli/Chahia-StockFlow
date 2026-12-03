/// Immutable domain and API models for Chahia StockFlow mobile app.
library;

class UserProfile {
  const UserProfile({
    required this.id,
    required this.username,
    required this.fullName,
    required this.roleName,
    required this.isActive,
  });

  final String id;
  final String username;
  final String fullName;
  final String roleName;
  final bool isActive;

  factory UserProfile.fromJson(Map<String, dynamic> json) {
    return UserProfile(
      id: json['id'] as String,
      username: json['username'] as String,
      fullName: json['full_name'] as String,
      roleName: json['role_name'] as String,
      isActive: json['is_active'] as bool,
    );
  }
}

class ArticleModel {
  const ArticleModel({
    required this.id,
    required this.code,
    required this.designation,
    required this.unit,
  });

  final String id;
  final String code;
  final String designation;
  final String unit;

  factory ArticleModel.fromJson(Map<String, dynamic> json) {
    return ArticleModel(
      id: json['id'] as String,
      code: json['code'] as String,
      designation: json['designation'] as String,
      unit: json['unit'] as String,
    );
  }
}

class SectionModel {
  const SectionModel({
    required this.id,
    required this.code,
    required this.name,
  });

  final int id;
  final String code;
  final String name;

  factory SectionModel.fromJson(Map<String, dynamic> json) {
    return SectionModel(
      id: json['id'] as int,
      code: json['code'] as String,
      name: json['name'] as String,
    );
  }
}

class DocumentLineModel {
  const DocumentLineModel({
    required this.id,
    required this.lineIndex,
    this.rawOcrCode,
    this.rawOcrDesignation,
    this.rawOcrQty,
    this.enteredArticleCode,
    this.quantity,
    this.unit,
    required this.matchType,
    this.ocrConfidence,
    required this.needsReview,
    required this.isConfirmed,
  });

  final String id;
  final int lineIndex;
  final String? rawOcrCode;
  final String? rawOcrDesignation;
  final String? rawOcrQty;
  final String? enteredArticleCode;
  final String? quantity;
  final String? unit;
  final String matchType;
  final double? ocrConfidence;
  final bool needsReview;
  final bool isConfirmed;

  factory DocumentLineModel.fromJson(Map<String, dynamic> json) {
    return DocumentLineModel(
      id: json['id'] as String,
      lineIndex: json['line_index'] as int,
      rawOcrCode: json['raw_ocr_code'] as String?,
      rawOcrDesignation: json['raw_ocr_designation'] as String?,
      rawOcrQty: json['raw_ocr_qty'] as String?,
      enteredArticleCode: json['entered_article_code'] as String?,
      quantity: json['quantity']?.toString(),
      unit: json['unit'] as String?,
      matchType: json['match_type'] as String? ?? 'unmatched',
      ocrConfidence: (json['ocr_confidence'] as num?)?.toDouble(),
      needsReview: json['needs_review'] as bool? ?? true,
      isConfirmed: json['is_confirmed'] as bool? ?? false,
    );
  }
}

class DocumentDetailModel {
  const DocumentDetailModel({
    required this.id,
    required this.documentNumber,
    this.paperBonNumber,
    this.sectionId,
    this.bonDate,
    required this.status,
    required this.lines,
    required this.duplicateWarnings,
  });

  final String id;
  final String documentNumber;
  final String? paperBonNumber;
  final int? sectionId;
  final String? bonDate;
  final String status;
  final List<DocumentLineModel> lines;
  final List<String> duplicateWarnings;

  factory DocumentDetailModel.fromJson(Map<String, dynamic> json) {
    final rawLines = (json['lines'] as List<dynamic>? ?? []);
    final rawDups = (json['duplicate_warnings'] as List<dynamic>? ?? []);
    return DocumentDetailModel(
      id: json['id'] as String,
      documentNumber: json['document_number'] as String,
      paperBonNumber: json['paper_bon_number'] as String?,
      sectionId: json['section_id'] as int?,
      bonDate: json['bon_date'] as String?,
      status: json['status'] as String,
      lines: rawLines
          .map((e) => DocumentLineModel.fromJson(e as Map<String, dynamic>))
          .toList(),
      duplicateWarnings: rawDups
          .map((e) =>
              'Doublon avec ${(e as Map<String, dynamic>)['existing_document_number']}')
          .toList(),
    );
  }
}

class BatchSummaryModel {
  const BatchSummaryModel({
    required this.id,
    required this.batchCode,
    required this.title,
    required this.status,
    required this.targetCount,
    this.totalDocuments = 0,
    this.contributors = const [],
  });

  final String id;
  final String batchCode;
  final String title;
  final String status;
  final int targetCount;
  final int totalDocuments;
  final List<String> contributors;

  factory BatchSummaryModel.fromJson(Map<String, dynamic> json) {
    return BatchSummaryModel(
      id: json['id'] as String,
      batchCode: json['batch_code'] as String,
      title: json['title'] as String,
      status: json['status'] as String,
      targetCount: json['target_count'] as int,
    );
  }
}

class QueuedBonItem {
  const QueuedBonItem({
    required this.idempotencyKey,
    required this.filename,
    required this.imageBase64,
    required this.status,
    required this.createdAtIso,
    this.lastError,
    this.uploadedDocumentId,
  });

  final String idempotencyKey;
  final String filename;
  final String imageBase64;
  final String status; // pending, uploading, uploaded, failed
  final String createdAtIso;
  final String? lastError;
  final String? uploadedDocumentId;

  QueuedBonItem copyWith({
    String? status,
    String? lastError,
    String? uploadedDocumentId,
  }) {
    return QueuedBonItem(
      idempotencyKey: idempotencyKey,
      filename: filename,
      imageBase64: imageBase64,
      status: status ?? this.status,
      createdAtIso: createdAtIso,
      lastError: lastError,
      uploadedDocumentId: uploadedDocumentId ?? this.uploadedDocumentId,
    );
  }

  Map<String, dynamic> toJson() => {
        'idempotency_key': idempotencyKey,
        'filename': filename,
        'image_base64': imageBase64,
        'status': status,
        'created_at_iso': createdAtIso,
        'last_error': lastError,
        'uploaded_document_id': uploadedDocumentId,
      };

  factory QueuedBonItem.fromJson(Map<String, dynamic> json) {
    return QueuedBonItem(
      idempotencyKey: json['idempotency_key'] as String,
      filename: json['filename'] as String,
      imageBase64: json['image_base64'] as String,
      status: json['status'] as String,
      createdAtIso: json['created_at_iso'] as String,
      lastError: json['last_error'] as String?,
      uploadedDocumentId: json['uploaded_document_id'] as String?,
    );
  }
}
