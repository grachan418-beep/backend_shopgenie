import 'package:camera/camera.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:image_picker/image_picker.dart';

Future<XFile?> pickProductPhoto(
  BuildContext context,
  ImagePicker picker, {
  double? maxWidth,
  double? maxHeight,
  bool allowGallery = false,
  String title = 'Product photo',
}) {
  Future<XFile?> pick(ImageSource source) => picker.pickImage(
        source: source,
        imageQuality: 85,
        maxWidth: maxWidth,
        maxHeight: maxHeight,
      );

  if (!kIsWeb && !allowGallery) return pick(ImageSource.camera);
  return _chooseProductPhoto(context, pick, title);
}

Future<XFile?> _chooseProductPhoto(
  BuildContext context,
  Future<XFile?> Function(ImageSource) pick,
  String title,
) async {
  final useCamera = await showDialog<bool>(
    context: context,
    builder: (context) => SimpleDialog(
      title: Text(title),
      children: [
        SimpleDialogOption(
          onPressed: () => Navigator.pop(context, true),
          child: const Text('Use camera'),
        ),
        SimpleDialogOption(
          onPressed: () => Navigator.pop(context, false),
          child: const Text('Choose image'),
        ),
      ],
    ),
  );
  if (!context.mounted || useCamera == null) return null;
  if (!useCamera) return pick(ImageSource.gallery);
  if (!kIsWeb) return pick(ImageSource.camera);
  return showDialog<XFile>(
    context: context,
    builder: (context) => const _BrowserCamera(),
  );
}

class _BrowserCamera extends StatefulWidget {
  const _BrowserCamera();

  @override
  State<_BrowserCamera> createState() => _BrowserCameraState();
}

class _BrowserCameraState extends State<_BrowserCamera> {
  CameraController? _controller;
  late final Future<void> _ready;
  bool _takingPhoto = false;
  String? _captureError;

  @override
  void initState() {
    super.initState();
    _ready = _initialize();
  }

  Future<void> _initialize() async {
    final cameras = await availableCameras();
    if (!mounted) return;
    if (cameras.isEmpty) throw StateError('No camera available.');
    final camera = cameras.firstWhere(
      (camera) => camera.lensDirection == CameraLensDirection.back,
      orElse: () => cameras.first,
    );
    final controller = CameraController(
      camera,
      ResolutionPreset.medium,
      enableAudio: false,
    );
    _controller = controller;
    await controller.initialize();
  }

  Future<void> _capture() async {
    setState(() {
      _takingPhoto = true;
      _captureError = null;
    });
    try {
      final photo = await _controller!.takePicture();
      final bytes = await photo.readAsBytes();
      if (mounted) {
        Navigator.pop(context, XFile.fromData(bytes, name: 'capture.jpg'));
      }
    } catch (_) {
      if (mounted) {
        setState(() {
          _takingPhoto = false;
          _captureError = 'Unable to capture a photo.';
        });
      }
    }
  }

  @override
  void dispose() {
    _controller?.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => FutureBuilder<void>(
        future: _ready,
        builder: (context, snapshot) {
          final ready = snapshot.connectionState == ConnectionState.done &&
              !snapshot.hasError;
          return AlertDialog(
            title: const Text('Camera'),
            content: SizedBox(
              width: 360,
              child: snapshot.hasError
                  ? const Text('Camera unavailable. Check Chrome permissions '
                      'or choose an image.')
                  : ready
                      ? Column(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            CameraPreview(_controller!),
                            if (_captureError != null) Text(_captureError!),
                          ],
                        )
                      : const LinearProgressIndicator(),
            ),
            actions: [
              TextButton(
                onPressed: () => Navigator.pop(context),
                child: const Text('Cancel'),
              ),
              if (ready)
                TextButton(
                  onPressed: _takingPhoto ? null : _capture,
                  child: const Text('Capture'),
                ),
            ],
          );
        },
      );
}
