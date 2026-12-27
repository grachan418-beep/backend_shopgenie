import 'dart:async' show TimeoutException;
import 'dart:convert';
import 'dart:io' show SocketException;

import 'package:http/http.dart' as http;
import 'package:http_parser/http_parser.dart';

import '../models/scan_result.dart';
import 'api_config.dart';
import 'package:image_picker/image_picker.dart';

// ---------------------------------------------------------------------------
// Error types
// ---------------------------------------------------------------------------

enum ScanErrorKind {
  /// 401 — access token missing or expired.
  unauthorized,

  /// 400 — image rejected by the backend (too small, wrong format, etc.).
  invalidImage,

  /// 503 or any unexpected non-200 response.
  unavailable,

  /// SocketException or TimeoutException — cannot reach the server.
  network,
}

class ScanApiException implements Exception {
  const ScanApiException({required this.kind, required this.message});

  final ScanErrorKind kind;
  final String message;

  @override
  String toString() => 'ScanApiException(${kind.name}): $message';
}

// ---------------------------------------------------------------------------
// ScanApiService
// ---------------------------------------------------------------------------

class ScanApiService {
  ScanApiService._();

  static const Duration _timeout = Duration(seconds: 60);

  // The endpoint under ApiConfig.baseUrl (which already ends with /api).
  static const String _endpoint = '/products/guest-scan/';

  // Shared TokenStorage instance — same pattern used elsewhere in the app.

  /// POST a product image to the backend scan endpoint and return a parsed
  /// [ScanResponse].
  ///
  /// Throws [ScanApiException] on every failure path.
  static Future<ScanResponse> scan({
    required String imagePath,
    XFile? image,
    double? latitude,
    double? longitude,
    double radiusKm = 5,
  }) async {
    final uri = Uri.parse('${ApiConfig.baseUrl}$_endpoint');

    // Resolve the content type from the file extension.
    final MediaType contentType = _mediaTypeFor(image?.name ?? imagePath);

    // Build the multipart request.
    final request = http.MultipartRequest('POST', uri);

    // Authorization header — omit if no token (server will return 401).
    request.headers['Accept'] = 'application/json';
    // Do NOT set Content-Type — the http package sets it with the boundary.

    // Attach the image file.
    request.files.add(
      http.MultipartFile.fromBytes(
        'image',
        await (image ?? XFile(imagePath)).readAsBytes(),
        filename:
            'scan.${contentType.subtype == 'jpeg' ? 'jpg' : contentType.subtype}',
        contentType: contentType,
      ),
    );

    // Optional location fields.
    if (latitude != null) {
      request.fields['latitude'] = latitude.toString();
    }
    if (longitude != null) {
      request.fields['longitude'] = longitude.toString();
    }
    request.fields['radius_km'] = radiusKm.toString();

    // Send with timeout.
    http.StreamedResponse streamed;
    try {
      streamed = await request.send().timeout(_timeout);
    } on SocketException {
      throw const ScanApiException(
        kind: ScanErrorKind.network,
        message: 'Cannot reach the server. Check your connection.',
      );
    } on TimeoutException {
      throw const ScanApiException(
        kind: ScanErrorKind.network,
        message: 'The request timed out. Check your connection.',
      );
    }

    // Read the full response body.
    final String body;
    try {
      body = await streamed.stream.bytesToString();
    } on Exception {
      throw const ScanApiException(
        kind: ScanErrorKind.unavailable,
        message: 'Failed to read the server response.',
      );
    }

    final int status = streamed.statusCode;

    if (status == 200) {
      return _parseBody(body);
    }

    if (status == 401) {
      throw const ScanApiException(
        kind: ScanErrorKind.unauthorized,
        message: 'Your session expired. Please log in again.',
      );
    }

    if (status == 400) {
      final msg = _firstFieldError(body) ??
          'The image was not accepted. Please try again.';
      throw ScanApiException(kind: ScanErrorKind.invalidImage, message: msg);
    }

    if (status == 503) {
      throw const ScanApiException(
        kind: ScanErrorKind.unavailable,
        message: 'Scanning is temporarily unavailable. Try again later.',
      );
    }

    // Any other non-200 status.
    throw ScanApiException(
      kind: ScanErrorKind.unavailable,
      message: 'Unexpected server error (HTTP $status).',
    );
  }

  // ---- helpers ----

  static ScanResponse _parseBody(String body) {
    Map<String, dynamic> decoded;
    try {
      decoded = jsonDecode(body) as Map<String, dynamic>;
    } on FormatException {
      throw const ScanApiException(
        kind: ScanErrorKind.unavailable,
        message: 'Could not parse the server response.',
      );
    }
    return ScanResponse.fromJson(decoded);
  }

  /// Extract the first human-readable error string from a DRF 400 body.
  static String? _firstFieldError(String body) {
    try {
      final decoded = jsonDecode(body);
      if (decoded is Map<String, dynamic>) {
        for (final value in decoded.values) {
          if (value is String && value.isNotEmpty) return value;
          if (value is List && value.isNotEmpty) {
            final first = value.first;
            if (first is String && first.isNotEmpty) return first;
          }
        }
      }
    } catch (_) {
      // fall through
    }
    return null;
  }

  /// Map a file path's extension to the correct [MediaType].
  /// Falls back to image/jpeg — the backend only accepts jpg/png/webp.
  static MediaType _mediaTypeFor(String path) {
    final lower = path.toLowerCase();
    if (lower.endsWith('.png')) return MediaType('image', 'png');
    if (lower.endsWith('.webp')) return MediaType('image', 'webp');
    // .jpg and .jpeg both map to image/jpeg (and so does the fallback).
    return MediaType('image', 'jpeg');
  }
}
