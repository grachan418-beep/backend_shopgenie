import 'dart:convert';

import 'package:http/http.dart' as http;
import 'package:flutter/foundation.dart';
import 'package:url_launcher/url_launcher.dart';
import 'api_config.dart';
import 'customer_browser_stub.dart'
    if (dart.library.js_interop) 'customer_browser_web.dart' as browser;
import 'token_storage.dart';

class CustomerApiException implements Exception {
  const CustomerApiException(this.message, this.status);
  final String message;
  final int status;
}

class CustomerApi {
  CustomerApi({TokenStorage? storage}) : _storage = storage ?? TokenStorage();
  final TokenStorage _storage;
  bool _completedOAuth = false;
  static const _androidCallback = 'shopgenie-customer://oauth/customer-oauth';
  static const _verifierKey = 'sg_customer_verifier';
  static const _pendingKey = 'sg_customer_pending';

  static bool acceptsAndroidCallback(Uri uri) =>
      uri.path == '/customer-oauth' &&
      ((uri.scheme == 'shopgenie-customer' && uri.host == 'oauth') ||
          !uri.hasScheme) &&
      (uri.queryParameters.containsKey('code') ||
          uri.queryParameters.containsKey('error'));

  Future<void> _storeFlow(String key, String value) async {
    if (kIsWeb) {
      browser.store(key, value);
    } else {
      await _storage.saveCustomerOAuthValue(key, value);
    }
  }

  Future<String?> _takeFlow(String key, {bool onlyIf = true}) async {
    if (!onlyIf) return null;
    if (kIsWeb) return browser.take(key);
    return _storage.takeCustomerOAuthValue(key);
  }

  Future<dynamic> request(String path,
      {String method = 'GET', Object? body, bool authenticated = true}) async {
    return _send('/customer$path', method, body, authenticated);
  }

  Future<dynamic> shopRequest(String shopPath, {String method = 'GET', Object? body, bool authenticated = false}) =>
      _send('/shops/$shopPath', method, body, authenticated);

  Future<dynamic> _send(String path, String method, Object? body, bool authenticated) async {
    final token = authenticated ? await _storage.getCustomerToken() : null;
    if (authenticated && (token == null || token.isEmpty)) {
      throw const CustomerApiException(
          'Continue with Google to use this feature.', 401);
    }
    final call =
        http.Request(method, Uri.parse(ApiConfig.fullUrl(path)));
    call.headers['Accept'] = 'application/json';
    if (token != null) call.headers['Authorization'] = 'Customer $token';
    if (body != null) {
      call.headers['Content-Type'] = 'application/json';
      call.body = jsonEncode(body);
    }
    final response = await http.Response.fromStream(
            await call.send().timeout(const Duration(seconds: 15)))
        .timeout(const Duration(seconds: 15));
    if (response.statusCode >= 200 && response.statusCode < 300) {
      return response.bodyBytes.isEmpty
          ? null
          : jsonDecode(utf8.decode(response.bodyBytes));
    }
    if (path == '/customer/session/' &&
        method == 'PATCH' &&
        response.statusCode == 400) {
      final errors = jsonDecode(utf8.decode(response.bodyBytes));
      if (errors is Map) {
        for (final field in ['full_name', 'phone_number']) {
          final messages = errors[field];
          if (messages is List &&
              messages.isNotEmpty &&
              messages.first is String) {
            throw CustomerApiException(messages.first as String, 400);
          }
        }
      }
    }
    final message = switch (response.statusCode) {
      401 => 'Continue with Google to use this feature.',
      403 => 'This request could not be authorized.',
      404 => 'This item is no longer available.',
      _ => 'Could not complete the request. Try again.',
    };
    throw CustomerApiException(message, response.statusCode);
  }

  Future<void> startGoogle({Map<String, Object>? pending}) async {
    final redirect = kIsWeb
        ? browser.callbackUrl
        : defaultTargetPlatform == TargetPlatform.android
            ? _androidCallback
            : null;
    if (redirect == null) {
      throw const CustomerApiException(
          'Customer Google sign-in is unavailable on this platform.', 400);
    }
    final data = await request('/session/google/start/',
        method: 'POST',
        authenticated: false,
        body: {'redirect': redirect}) as Map<String, dynamic>;
    await _storeFlow(_verifierKey, data['verifier'] as String);
    await _storeFlow(_pendingKey, pending == null ? '' : jsonEncode(pending));
    final url = data['url'] as String;
    if (kIsWeb) {
      browser.navigate(url);
    } else if (!await launchUrl(Uri.parse(url),
        mode: LaunchMode.externalApplication)) {
      await _takeFlow(_verifierKey);
      await _takeFlow(_pendingKey);
      throw const CustomerApiException('Could not open Google sign-in.', 400);
    }
  }

  Future<Map<String, dynamic>?> restore({Uri? callback}) async {
    final query = (kIsWeb ? Uri.base : callback)?.queryParameters;
    final code = query?['code'];
    final verifier = await _takeFlow(_verifierKey, onlyIf: code != null);
    if (code != null && verifier != null && verifier.isNotEmpty) {
      browser.clearCallback();
      try {
        final data = await request('/session/google/',
            method: 'POST',
            authenticated: false,
            body: {'code': code, 'verifier': verifier}) as Map<String, dynamic>;
        await _storage.saveCustomerToken(data['access'] as String);
        _completedOAuth = true;
        return data['user'] as Map<String, dynamic>;
      } catch (_) {
        await _takeFlow(_pendingKey);
        rethrow;
      }
    }
    if (code != null || query?.containsKey('error') == true) {
      browser.clearCallback();
      await _takeFlow(_verifierKey);
      await _takeFlow(_pendingKey);
    }
    if (await _storage.getCustomerToken() == null) return null;
    try {
      return await request('/session/') as Map<String, dynamic>;
    } on CustomerApiException catch (error) {
      if (error.status == 401 || error.status == 403)
        await _storage.clearCustomerToken();
      rethrow;
    }
  }

  Future<Map<String, dynamic>?> takePending() async {
    if (!_completedOAuth) return null;
    final value = await _takeFlow(_pendingKey);
    if (value == null || value.isEmpty) return null;
    return jsonDecode(value) as Map<String, dynamic>;
  }
}
