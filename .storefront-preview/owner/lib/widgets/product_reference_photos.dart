import 'package:flutter/material.dart';
import 'package:image_picker/image_picker.dart';

import '../services/api_service.dart';
import 'product_photo_picker.dart';

class ProductReferencePhotos extends StatefulWidget {
  const ProductReferencePhotos({super.key, required this.productId});

  final int productId;

  @override
  State<ProductReferencePhotos> createState() => _ProductReferencePhotosState();
}

class _ProductReferencePhotosState extends State<ProductReferencePhotos> {
  final _api = ApiService();
  final _picker = ImagePicker();
  List<Map<String, dynamic>> _images = [];
  final List<XFile> _selected = [];
  XFile? _display;
  String? _status;
  String? _message;
  bool _busy = true;
  bool _replace = false;

  String get _path => '/api/products/${widget.productId}/images/';
  int get _aiCount => _images.where((image) => image['kind'] == 'AI').length;
  int get _limit => _replace ? 3 : (3 - _aiCount).clamp(0, 3).toInt();

  @override
  void initState() {
    super.initState();
    _run(_load);
  }

  Future<void> _load() async {
    final result = await _api.get(_path, forceRefresh: true) as Map<String, dynamic>;
    if (!mounted) return;
    _images = (result['images'] as List<dynamic>).cast<Map<String, dynamic>>();
    _status = result['ai_sync_status'] as String?;
  }

  Future<void> _run(Future<void> Function() action) async {
    setState(() {
      _busy = true;
      _message = null;
    });
    try {
      await action();
    } catch (error) {
      if (mounted) _message = error.toString();
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _pick({required bool display}) => _run(() async {
        final photo =
            await pickProductPhoto(context, _picker, allowGallery: true);
        if (photo == null || !mounted) return;
        if (display) {
          _display = photo;
        } else {
          _selected.add(photo);
        }
      });

  Future<void> _upload() => _run(() async {
        await _api.postMultipart(
          _path,
          fields: {'replace_ai': _replace.toString()},
          files: {
            if (_display != null) 'display_image': [_display!],
            if (_selected.isNotEmpty) 'ai_images': _selected,
          },
        );
        if (!mounted) return;
        _display = null;
        _selected.clear();
        _replace = false;
        await _load();
        if (mounted) _message = 'Photos saved.';
      });

  Widget _preview(Map<String, dynamic> image) {
    final id = image['id'];
    if (id is! int) return const SizedBox.shrink();
    final token = _api.token;
    return Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        Image.network(
          '${_api.baseUrl}$_path$id/',
          headers: {if (token != null) 'Authorization': 'Bearer $token'},
          width: 74,
          height: 74,
          fit: BoxFit.cover,
          errorBuilder: (_, __, ___) => const SizedBox(
            width: 74,
            height: 74,
            child: Icon(Icons.broken_image_outlined),
          ),
        ),
        if (image['kind'] == 'AI' && _aiCount > 2)
          IconButton(
            tooltip: 'Remove AI photo',
            onPressed: _busy
                ? null
                : () => _run(() async {
                      await _api.delete('$_path$id/');
                      await _load();
                    }),
            icon: const Icon(Icons.delete_outline),
          )
        else
          Text(image['kind'] == 'DISPLAY' ? 'Display' : 'AI reference'),
      ],
    );
  }

  @override
  Widget build(BuildContext context) {
    final status = switch (_status) {
      'SYNCED' => 'Indexed',
      'FAILED' => 'Enrollment failed',
      'NOT_SYNCED' => _aiCount < 2 ? 'Needs AI photos' : 'Awaiting enrollment',
      _ => 'Status unavailable',
    };
    final canUpload = (_display != null || _selected.isNotEmpty) &&
        (!_replace || _selected.isEmpty || _selected.length >= 2);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text('Product reference photos',
            style: Theme.of(context).textTheme.titleMedium),
        Text('$_aiCount AI photos · $status'),
        const Text('Use 2–3 clear photos of the exact product and size.'),
        if (_busy) const LinearProgressIndicator(),
        if (_message != null) Text(_message!),
        Wrap(spacing: 8, children: _images.map(_preview).toList()),
        if (_display != null)
          ActionChip(
              label: Text(_display!.name),
              onPressed: _busy ? null : () => setState(() => _display = null)),
        Wrap(
          spacing: 6,
          children: _selected
              .map((photo) => InputChip(
                    label: Text(photo.name),
                    onDeleted: _busy
                        ? null
                        : () => setState(() => _selected.remove(photo)),
                  ))
              .toList(),
        ),
        if (_aiCount > 0)
          SwitchListTile(
            title: const Text('Replace AI photos'),
            value: _replace,
            onChanged: _busy
                ? null
                : (value) => setState(() {
                      _replace = value;
                      _selected.clear();
                    }),
          ),
        Wrap(
          spacing: 8,
          children: [
            OutlinedButton(
              onPressed: _busy ? null : () => _pick(display: true),
              child: const Text('Choose display photo'),
            ),
            OutlinedButton(
              onPressed: _busy || _selected.length >= _limit
                  ? null
                  : () => _pick(display: false),
              child: const Text('Add AI photo'),
            ),
            FilledButton(
                onPressed: _busy || !canUpload ? null : _upload,
                child: const Text('Save photos')),
            TextButton(
                onPressed: _busy ? null : () => _run(_load),
                child: const Text('Refresh status')),
            if (_aiCount >= 2 && _status != 'SYNCED')
              TextButton(
                onPressed: _busy
                    ? null
                    : () => _run(() async {
                          await _api.postMultipart(_path,
                              fields: {'retry': 'true'}, files: {});
                          await _load();
                        }),
                child: const Text('Retry enrollment'),
              ),
          ],
        ),
      ],
    );
  }
}
