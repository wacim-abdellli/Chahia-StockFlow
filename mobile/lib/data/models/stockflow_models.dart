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

class DuplicateWarningModel {
  const DuplicateWarningModel({
    required this.existingDocumentId,
    required this.existingDocumentNumber,
    required this.existingStatus,
    required this.reason,
  });

  final String existingDocumentId;
  final String existingDocumentNumber;
  final String existingStatus;
  final String reason;

  factory DuplicateWarningModel.fromJson(Map<String, dynamic> json) {
    return DuplicateWarningModel(
      existingDocumentId: json['existing_document_id'] as String? ?? '',
      existingDocumentNumber: json['existing_document_number'] as String? ?? '',
      existingStatus: json['existing_status'] as String? ?? '',
      reason: json['reason'] as String? ?? 'Doublon détecté',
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
    this.quantityRequested,
    this.unit,
    this.lotNumber,
    required this.matchType,
    this.ocrConfidence,
    this.matchScore,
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
  final String? quantityRequested;
  final String? unit;
  final String? lotNumber;
  final String matchType;
  final double? ocrConfidence;
  final double? matchScore;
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
      quantityRequested: json['quantity_requested']?.toString(),
      unit: json['unit'] as String?,
      lotNumber: json['lot_number'] as String?,
      matchType: json['match_type'] as String? ?? 'unmatched',
      ocrConfidence: (json['ocr_confidence'] as num?)?.toDouble(),
      matchScore: (json['match_score'] as num?)?.toDouble(),
      needsReview: json['needs_review'] as bool? ?? true,
      isConfirmed: json['is_confirmed'] as bool? ?? false,
    );
  }
}

class DocumentSummaryModel {
  const DocumentSummaryModel({
    required this.id,
    required this.documentNumber,
    this.paperBonNumber,
    this.sectionId,
    this.bonDate,
    this.hasSignature,
    required this.status,
    required this.lineCount,
    required this.needsReviewCount,
    this.latestReturnComment,
    this.sageDocRef,
    this.createdAt,
  });

  final String id;
  final String documentNumber;
  final String? paperBonNumber;
  final int? sectionId;
  final String? bonDate;
  final bool? hasSignature;
  final String status;
  final int lineCount;
  final int needsReviewCount;
  final String? latestReturnComment;
  final String? sageDocRef;
  final String? createdAt;

  factory DocumentSummaryModel.fromJson(Map<String, dynamic> json) {
    return DocumentSummaryModel(
      id: json['id'] as String,
      documentNumber: json['document_number'] as String,
      paperBonNumber: json['paper_bon_number'] as String?,
      sectionId: json['section_id'] as int?,
      bonDate: json['bon_date'] as String?,
      hasSignature: json['has_signature'] as bool?,
      status: json['status'] as String,
      lineCount: json['line_count'] as int? ?? 0,
      needsReviewCount: json['needs_review_count'] as int? ?? 0,
      latestReturnComment: json['latest_return_comment'] as String?,
      sageDocRef: json['sage_doc_ref'] as String?,
      createdAt: json['created_at'] as String?,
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
    this.hasSignature,
    required this.status,
    this.version = 1,
    required this.lines,
    required this.duplicateWarnings,
    this.duplicateDetails = const [],
    this.latestReturnComment,
    this.hasPreprocessedImage = false,
    this.hasOriginalImage = false,
  });

  final String id;
  final String documentNumber;
  final String? paperBonNumber;
  final int? sectionId;
  final String? bonDate;
  final bool? hasSignature;
  final String status;
  final int version;
  final List<DocumentLineModel> lines;
  final List<String> duplicateWarnings;
  final List<DuplicateWarningModel> duplicateDetails;
  final String? latestReturnComment;
  final bool hasPreprocessedImage;
  final bool hasOriginalImage;

  bool get isEditable =>
      status == 'draft' ||
      status == 'needs_correction' ||
      status == 'verified' ||
      status == 'failed';

  factory DocumentDetailModel.fromJson(Map<String, dynamic> json) {
    final rawLines = (json['lines'] as List<dynamic>? ?? []);
    final rawDups = (json['duplicate_warnings'] as List<dynamic>? ?? []);
    final rawAtts = (json['attachments'] as List<dynamic>? ?? []);
    final dupDetails = rawDups
        .map((e) => DuplicateWarningModel.fromJson(e as Map<String, dynamic>))
        .toList();
    final attKinds = rawAtts
        .map((e) => (e as Map<String, dynamic>)['kind']?.toString() ?? '')
        .toSet();
    return DocumentDetailModel(
      id: json['id'] as String,
      documentNumber: json['document_number'] as String,
      paperBonNumber: json['paper_bon_number'] as String?,
      sectionId: json['section_id'] as int?,
      bonDate: json['bon_date'] as String?,
      hasSignature: json['has_signature'] as bool?,
      status: json['status'] as String,
      version: json['version'] as int? ?? 1,
      lines: rawLines
          .map((e) => DocumentLineModel.fromJson(e as Map<String, dynamic>))
          .toList(),
      duplicateWarnings: dupDetails
          .map((e) => 'Doublon avec ${e.existingDocumentNumber} (${e.existingStatus})')
          .toList(),
      duplicateDetails: dupDetails,
      latestReturnComment: json['latest_return_comment'] as String?,
      hasPreprocessedImage: attKinds.contains('preprocessed'),
      hasOriginalImage: attKinds.contains('original'),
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
    this.registeredDocuments = 0,
    this.contributors = const [],
  });

  final String id;
  final String batchCode;
  final String title;
  final String status;
  final int targetCount;
  final int totalDocuments;
  final int registeredDocuments;
  final List<String> contributors;

  factory BatchSummaryModel.fromJson(Map<String, dynamic> json) {
    return BatchSummaryModel(
      id: json['id'] as String,
      batchCode: json['batch_code'] as String,
      title: json['title'] as String,
      status: json['status'] as String,
      targetCount: json['target_count'] as int,
      totalDocuments: json['document_count'] as int? ?? 0,
      registeredDocuments: json['registered_count'] as int? ?? 0,
    );
  }
}

class BatchDetailModel {
  const BatchDetailModel({
    required this.batch,
    required this.contributors,
    required this.duplicateWarnings,
    required this.documents,
  });

  final BatchSummaryModel batch;
  final List<String> contributors;
  final List<String> duplicateWarnings;
  final List<DocumentSummaryModel> documents;

  factory BatchDetailModel.fromJson(Map<String, dynamic> json) {
    final batchMap = json['batch'] as Map<String, dynamic>;
    final countsMap = json['counts'] as Map<String, dynamic>? ?? {};
    final baseBatch = BatchSummaryModel.fromJson(batchMap);
    final contributors = (json['contributor_usernames'] as List<dynamic>? ?? [])
        .map((e) => e.toString())
        .toList();
    final batchWithCounts = BatchSummaryModel(
      id: baseBatch.id,
      batchCode: baseBatch.batchCode,
      title: baseBatch.title,
      status: baseBatch.status,
      targetCount: baseBatch.targetCount,
      totalDocuments: countsMap['total'] as int? ?? baseBatch.totalDocuments,
      registeredDocuments:
          countsMap['registered_in_sage'] as int? ?? baseBatch.registeredDocuments,
      contributors: contributors,
    );
    return BatchDetailModel(
      batch: batchWithCounts,
      contributors: contributors,
      duplicateWarnings: (json['duplicate_warnings'] as List<dynamic>? ?? [])
          .map((e) => e.toString())
          .toList(),
      documents: (json['documents'] as List<dynamic>? ?? [])
          .map((e) => DocumentSummaryModel.fromJson(e as Map<String, dynamic>))
          .toList(),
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
    String? imageBase64,
    String? lastError,
    bool clearLastError = false,
    String? uploadedDocumentId,
  }) {
    return QueuedBonItem(
      idempotencyKey: idempotencyKey,
      filename: filename,
      imageBase64: imageBase64 ?? this.imageBase64,
      status: status ?? this.status,
      createdAtIso: createdAtIso,
      lastError: clearLastError ? null : (lastError ?? this.lastError),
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
      imageBase64: json['image_base64'] as String? ?? '',
      status: json['status'] as String,
      createdAtIso: json['created_at_iso'] as String,
      lastError: json['last_error'] as String?,
      uploadedDocumentId: json['uploaded_document_id'] as String?,
    );
  }
}
