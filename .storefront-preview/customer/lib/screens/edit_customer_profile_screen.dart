import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../models/auth_models.dart';
import '../providers/auth_provider.dart';
import '../services/customer_api.dart';

class EditCustomerProfileScreen extends StatefulWidget {
  const EditCustomerProfileScreen({super.key, required this.user});
  final AuthUser user;

  @override
  State<EditCustomerProfileScreen> createState() => _EditCustomerProfileState();
}

class _EditCustomerProfileState extends State<EditCustomerProfileScreen> {
  final _form = GlobalKey<FormState>();
  late final _name = TextEditingController(text: widget.user.fullName);
  late final _phone = TextEditingController(text: widget.user.phoneNumber);
  String? _error;
  bool _saving = false;

  @override
  void dispose() {
    _name.dispose();
    _phone.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    if (_saving || !_form.currentState!.validate()) return;
    setState(() {
      _saving = true;
      _error = null;
    });
    try {
      await context.read<AuthProvider>().saveCustomerProfile(
            fullName: _name.text.trim(),
            phoneNumber: _phone.text.trim(),
          );
      if (mounted) Navigator.pop(context, true);
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _saving = false;
        _error = error is CustomerApiException
            ? error.message
            : 'Could not save your profile. Try again.';
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Scaffold(
      appBar: AppBar(
        title: const Text('Edit Profile'),
        automaticallyImplyLeading: !_saving,
      ),
      body: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 520),
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(24),
            child: Form(
              key: _form,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Icon(Icons.account_circle_outlined,
                      size: 56, color: theme.colorScheme.primary),
                  const SizedBox(height: 24),
                  TextFormField(
                    key: const ValueKey('customer-profile-name'),
                    controller: _name,
                    enabled: !_saving,
                    maxLength: 60,
                    textCapitalization: TextCapitalization.words,
                    textInputAction: TextInputAction.next,
                    decoration: const InputDecoration(labelText: 'Full name'),
                    validator: (value) => (value ?? '').trim().length < 2
                        ? 'Enter your full name.'
                        : null,
                  ),
                  TextFormField(
                    initialValue: widget.user.email,
                    readOnly: true,
                    decoration: const InputDecoration(
                      labelText: 'Verified Google email',
                      helperText: 'This email is managed through Google.',
                      suffixIcon: Icon(Icons.lock_outline),
                    ),
                  ),
                  const SizedBox(height: 20),
                  TextFormField(
                    key: const ValueKey('customer-profile-phone'),
                    controller: _phone,
                    enabled: !_saving,
                    keyboardType: TextInputType.phone,
                    maxLength: 30,
                    decoration: const InputDecoration(
                      labelText: 'Mobile number (optional)',
                      hintText: '+91 9876543210',
                    ),
                    validator: (value) {
                      final number =
                          (value ?? '').replaceAll(RegExp(r'[\s()-]'), '');
                      return number.isNotEmpty &&
                              !RegExp(r'^(?:\+?91)?[6-9][0-9]{9}$')
                                  .hasMatch(number)
                          ? 'Enter a valid 10-digit Indian mobile number.'
                          : null;
                    },
                  ),
                  if (_error != null)
                    Semantics(
                      liveRegion: true,
                      child: Text(_error!,
                          style: TextStyle(color: theme.colorScheme.error)),
                    ),
                  const SizedBox(height: 20),
                  FilledButton(
                    onPressed: _saving ? null : _save,
                    child: Text(_saving ? 'Saving…' : 'Save Changes'),
                  ),
                  TextButton(
                    onPressed: _saving ? null : () => Navigator.pop(context),
                    child: const Text('Cancel'),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}
