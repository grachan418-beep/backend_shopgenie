import 'dart:js_interop';

@JS('window.sessionStorage.setItem')
external void _store(JSString key, JSString value);

@JS('window.sessionStorage.getItem')
external JSString? _get(JSString key);

@JS('window.sessionStorage.removeItem')
external void _remove(JSString key);

@JS('window.location.assign')
external void _navigate(JSString url);

@JS('window.history.replaceState')
external void _replaceState(JSAny? state, JSString title, JSString url);

String get callbackUrl => '${Uri.base.origin}/';
void store(String key, String value) => _store(key.toJS, value.toJS);
String? take(String key, {bool onlyIf = true}) {
  if (!onlyIf) return null;
  final value = _get(key.toJS)?.toDart;
  _remove(key.toJS);
  return value;
}

void clearCallback() => _replaceState(null, ''.toJS, '/'.toJS);
void navigate(String url) => _navigate(url.toJS);
