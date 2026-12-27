import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:geolocator/geolocator.dart';

enum LocationStatus { success, permissionDenied, permissionDeniedForever, serviceDisabled, error }

class LocationResult {
  final double? latitude;
  final double? longitude;
  final double? accuracyMetres;
  final LocationStatus status;
  final String message;

  LocationResult({
    required this.latitude,
    required this.longitude,
    this.accuracyMetres,
    required this.status,
    required this.message,
  });
}

class LocationHelper {
  // Get current location, handling all permission / service cases.
  static Future<LocationResult> getCurrentLocation() async {
    try {
      return await _requestLocation().timeout(const Duration(seconds: 15));
    } on TimeoutException {
      return LocationResult(
        latitude: null,
        longitude: null,
        status: LocationStatus.error,
        message: 'Location took too long. Search for an address or choose a point on the map.',
      );
    } on PermissionDeniedException {
      return LocationResult(
        latitude: null,
        longitude: null,
        status: LocationStatus.permissionDenied,
        message: 'Allow location access or choose a point on the map.',
      );
    } catch (_) {
      return LocationResult(
        latitude: null,
        longitude: null,
        status: LocationStatus.error,
        message: 'Could not get your location. Search for an address or choose a point on the map.',
      );
    }
  }

  static Future<LocationResult> _requestLocation() async {
    // On web, the position request itself prompts for permission.
    // requestPermission also asks for a position, without a browser timeout.
    if (!kIsWeb) {
      // Check location services.
      if (!await Geolocator.isLocationServiceEnabled()) {
        return LocationResult(
          latitude: null,
          longitude: null,
          status: LocationStatus.serviceDisabled,
          message: 'Location services are disabled.',
        );
      }

      // Check permission.
      LocationPermission permission = await Geolocator.checkPermission();
      if (permission == LocationPermission.denied) {
        permission = await Geolocator.requestPermission();
      }

      if (permission == LocationPermission.deniedForever) {
        return LocationResult(
          latitude: null,
          longitude: null,
          status: LocationStatus.permissionDeniedForever,
          message: 'Location permission permanently denied.',
        );
      }

      if (permission != LocationPermission.whileInUse && permission != LocationPermission.always) {
        return LocationResult(
          latitude: null,
          longitude: null,
          status: LocationStatus.permissionDenied,
          message: 'Location permission denied.',
        );
      }

    }

    final position = await Geolocator.getCurrentPosition(
      locationSettings: LocationSettings(
        accuracy: LocationAccuracy.high,
        timeLimit: const Duration(seconds: 15),
      ),
    );
    return LocationResult(
      latitude: position.latitude,
      longitude: position.longitude,
      accuracyMetres: position.accuracy.isFinite && position.accuracy > 0
          ? position.accuracy
          : null,
      status: LocationStatus.success,
      message: 'Location obtained.',
    );
  }

  // Validators – required, numeric range.
  static String? validateLatitude(String? v) {
    final input = v?.trim() ?? '';
    if (input.isEmpty) return 'Latitude is required.';
    final double? val = double.tryParse(input);
    if (val == null) return 'Enter a valid latitude.';
    if (val < -90 || val > 90) return 'Latitude must be between -90 and 90.';
    return null;
  }

  static String? validateLongitude(String? v) {
    final input = v?.trim() ?? '';
    if (input.isEmpty) return 'Longitude is required.';
    final double? val = double.tryParse(input);
    if (val == null) return 'Enter a valid longitude.';
    if (val < -180 || val > 180) return 'Longitude must be between -180 and 180.';
    return null;
  }

  static bool isValidPair(Object? lat, Object? lng) {
    double? latitude;
    double? longitude;
    if (lat is String) latitude = double.tryParse(lat);
    if (lat is num) latitude = lat.toDouble();
    if (lng is String) longitude = double.tryParse(lng);
    if (lng is num) longitude = lng.toDouble();
    if (latitude == null || longitude == null) return false;
    if (latitude.isNaN || longitude.isNaN) return false;
    if (latitude < -90 || latitude > 90) return false;
    if (longitude < -180 || longitude > 180) return false;
    // Reject exact 0,0 pair as meaningless location.
    if (latitude == 0 && longitude == 0) return false;
    return true;
  }

  static Future<void> openAppSettings() async => await Geolocator.openAppSettings();
  static Future<void> openLocationSettings() async => await Geolocator.openLocationSettings();
}

