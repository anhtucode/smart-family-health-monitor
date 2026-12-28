import 'dart:typed_data';

import 'package:material_ui/material_ui.dart';

import 'api.dart';
import 'device_code.dart';
import 'device_qr.dart';
import 'session.dart';
import 'widgets.dart';

const _permissions = [
  ('canViewHealth', 'can_view_health', 'Xem dữ liệu sức khỏe'),
  ('canReceiveAlert', 'can_receive_alert', 'Nhận thông báo cảnh báo'),
  ('canManageAlert', 'can_manage_alert', 'Quản lý quy tắc cảnh báo'),
  ('canManageProfile', 'can_manage_profile', 'Chỉnh sửa thông tin hồ sơ'),
  ('canManageDevice', 'can_manage_device', 'Quản lý thiết bị/giám sát'),
];

class FormFieldSpec {
  final String key, label, kind;
  final List<String> choices;
  final bool required;
  const FormFieldSpec(
    this.key,
    this.label, {
    this.kind = 'text',
    this.choices = const [],
    this.required = false,
  });
}

Future<Json?> editFields(
  BuildContext context,
  String title,
  List<FormFieldSpec> fields, {
  Json initial = const {},
  String? Function(Json)? validate,
}) => showDialog<Json>(
  context: context,
  builder: (_) => _FieldsDialog(
    title: title,
    fields: fields,
    initial: initial,
    validate: validate,
  ),
);

class _FieldsDialog extends StatefulWidget {
  final String title;
  final List<FormFieldSpec> fields;
  final Json initial;
  final String? Function(Json)? validate;
  const _FieldsDialog({
    required this.title,
    required this.fields,
    required this.initial,
    required this.validate,
  });
  @override
  State<_FieldsDialog> createState() => _FieldsDialogState();
}

class _FieldsDialogState extends State<_FieldsDialog> {
  final form = GlobalKey<FormState>();
  final controllers = <String, TextEditingController>{};
  final values = <String, dynamic>{};
  String? error;
  @override
  void initState() {
    super.initState();
    for (final f in widget.fields) {
      if (f.kind == 'bool') {
        values[f.key] = widget.initial[f.key] == true;
      } else if (f.choices.isNotEmpty) {
        values[f.key] = widget.initial[f.key] ?? f.choices.first;
      } else {
        controllers[f.key] = TextEditingController(
          text: widget.initial[f.key]?.toString() ?? '',
        );
      }
    }
  }

  @override
  void dispose() {
    for (final c in controllers.values) {
      c.dispose();
    }
    super.dispose();
  }

  void save() {
    if (!form.currentState!.validate()) return;
    for (final f in widget.fields) {
      final text = controllers[f.key]?.text.trim();
      if (text != null)
        values[f.key] = f.kind == 'number' || f.kind == 'integer'
            ? num.tryParse(text)
            : text;
    }
    final message = widget.validate?.call(values);
    if (message != null) {
      setState(() => error = message);
      return;
    }
    Navigator.pop(context, Json.from(values));
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
    title: Text(widget.title),
    content: SizedBox(
      width: 450,
      child: Form(
        key: form,
        child: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              for (final f in widget.fields)
                Padding(
                  padding: const EdgeInsets.only(bottom: 14),
                  child: f.kind == 'bool'
                      ? SwitchListTile(
                          title: Text(f.label),
                          value: values[f.key] == true,
                          onChanged: (v) => setState(() => values[f.key] = v),
                        )
                      : f.choices.isNotEmpty
                      ? DropdownButtonFormField<String>(
                          initialValue: '${values[f.key]}',
                          decoration: InputDecoration(labelText: f.label),
                          items: f.choices
                              .map(
                                (v) =>
                                    DropdownMenuItem(value: v, child: Text(v)),
                              )
                              .toList(),
                          onChanged: (v) => values[f.key] = v,
                        )
                      : TextFormField(
                          readOnly: f.kind == 'fixed',
                          controller: controllers[f.key],
                          decoration: InputDecoration(labelText: f.label),
                          keyboardType:
                              f.kind == 'number' || f.kind == 'integer'
                              ? const TextInputType.numberWithOptions(
                                  decimal: true,
                                  signed: true,
                                )
                              : f.kind == 'email'
                              ? TextInputType.emailAddress
                              : TextInputType.text,
                          validator: (text) {
                            if (text == null || text.trim().isEmpty)
                              return f.required ? 'Không được để trống' : null;
                            if (f.kind == 'number' || f.kind == 'integer') {
                              final number = num.tryParse(text);
                              if (number == null ||
                                  !number.isFinite ||
                                  f.kind == 'integer' && number is! int)
                                return 'Nhập số ${f.kind == 'integer' ? 'nguyên' : 'hợp lệ'}';
                            }
                            return null;
                          },
                        ),
                ),
              if (error != null)
                Text(
                  error!,
                  style: TextStyle(color: Theme.of(context).colorScheme.error),
                ),
            ],
          ),
        ),
      ),
    ),
    actions: [
      TextButton(
        onPressed: () => Navigator.pop(context),
        child: const Text('Hủy'),
      ),
      FilledButton(onPressed: save, child: const Text('Lưu')),
    ],
  );
}

class ManagementPage extends StatefulWidget {
  final AppSession session;
  final String profile, name;
  final Json rights;
  final ValueChanged<String>? onRenamed;
  final Future<Uint8List?> Function() chooseQr;
  const ManagementPage({
    super.key,
    required this.session,
    required this.profile,
    required this.name,
    required this.rights,
    this.onRenamed,
    this.chooseQr = chooseDeviceImage,
  });
  @override
  State<ManagementPage> createState() => _ManagementPageState();
}

class _ManagementPageState extends State<ManagementPage> {
  late Future<dynamic> data;
  String get path => '/api/profiles/${widget.profile}';
  @override
  void initState() {
    super.initState();
    reload();
  }

  void reload() => setState(() {
    data = load();
  });
  Future<Json> load() async {
    final result = <String, dynamic>{};
    if (widget.rights['is_manager'] == true)
      result['grants'] = await widget.session.call('GET', '$path/grants');
    if (widget.rights['MANAGE_ALERT'] == true)
      result['rules'] = await widget.session.call('GET', '$path/alert-rules');
    if (widget.rights['MANAGE_DEVICE'] == true) {
      result['devices'] = await widget.session.call('GET', '/api/devices');
      result['monitoring'] = await widget.session.call(
        'GET',
        '$path/device-management',
      );
    }
    return result;
  }

  Future<void> perform(String method, String endpoint, {Object? body}) async {
    try {
      await widget.session.call(method, endpoint, body: body);
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Yêu cầu đã được tiếp nhận.')),
        );
        reload();
      }
    } catch (e) {
      if (mounted) showError(context, e);
    }
  }

  Future<void> editRule([Json? rule]) async {
    final value = await editFields(
      context,
      rule == null ? 'Thêm quy tắc cảnh báo' : 'Sửa quy tắc',
      const [
        FormFieldSpec('metric', 'Chỉ số', choices: ['HEART_RATE', 'SPO2']),
        FormFieldSpec(
          'minValue',
          'Ngưỡng dưới (có thể bỏ trống)',
          kind: 'number',
        ),
        FormFieldSpec(
          'maxValue',
          'Ngưỡng trên (có thể bỏ trống)',
          kind: 'number',
        ),
        FormFieldSpec(
          'durationSeconds',
          'Thời gian duy trì (giây)',
          kind: 'integer',
          required: true,
        ),
        FormFieldSpec('enabled', 'Bật quy tắc', kind: 'bool'),
      ],
      initial: rule == null
          ? {'enabled': true}
          : {
              'metric': rule['metric'],
              'minValue': rule['min_value'],
              'maxValue': rule['max_value'],
              'durationSeconds': rule['duration_seconds'],
              'enabled': rule['enabled'],
            },
    );
    if (value == null) return;
    if (rule != null) value['version'] = rule['version'];
    await perform(
      rule == null ? 'POST' : 'PUT',
      rule == null
          ? '$path/alert-rules'
          : '$path/alert-rules/${rule['rule_id']}',
      body: value,
    );
  }

  Future<void> grant(List<Json> grants, [Json? existing]) async {
    final value = await editFields(
      context,
      existing == null ? 'Chia sẻ quyền hồ sơ' : 'Sửa quyền hồ sơ',
      [
        FormFieldSpec(
          'viewerEmail',
          'Email tài khoản nhận quyền',
          kind: existing == null ? 'email' : 'fixed',
          required: true,
        ),
        for (final (key, _, label) in _permissions)
          FormFieldSpec(key, label, kind: 'bool'),
      ],
      initial: {
        if (existing != null) 'viewerEmail': existing['email'],
        for (final (key, field, _) in _permissions)
          key: existing?[field] == true,
      },
      validate: (draft) {
        final email = (draft['viewerEmail'] as String).toLowerCase();
        if (existing == null &&
            grants.any(
              (g) =>
                  g['status'] == 'ACTIVE' &&
                  '${g['email']}'.toLowerCase() == email,
            )) {
          return 'Người này đã có quyền. Chọn “Sửa quyền” trong danh sách để cập nhật.';
        }
        if (!_permissions.any((p) => draft[p.$1] == true)) {
          return existing == null
              ? 'Chọn ít nhất một quyền.'
              : 'Để bỏ tất cả quyền, hãy dùng “Thu hồi quyền”.';
        }
        return null;
      },
    );
    if (value != null && mounted)
      await perform('PUT', '$path/grants', body: value);
  }

  Future<void> linkFamily() async {
    try {
      final families = objects(
        await widget.session.call('GET', '/api/families'),
      );
      if (!mounted) return;
      final selected = await showDialog<String>(
        context: context,
        builder: (ctx) => SimpleDialog(
          title: const Text('Liên kết với gia đình'),
          children: [
            if (families.isEmpty)
              const Padding(
                padding: EdgeInsets.all(20),
                child: Text('Bạn chưa tham gia gia đình nào.'),
              ),
            for (final f in families)
              SimpleDialogOption(
                onPressed: () => Navigator.pop(ctx, '${f['family_id']}'),
                child: Text('${f['name']}'),
              ),
          ],
        ),
      );
      if (selected != null)
        await perform('POST', '$path/families', body: {'familyId': selected});
    } catch (e) {
      if (mounted) showError(context, e);
    }
  }

  bool claiming = false;
  Future<void> claim({required bool image}) async {
    if (claiming) return;
    final bearer = widget.session.api.token;
    bool current() =>
        mounted && bearer != null && bearer == widget.session.api.token;
    setState(() => claiming = true);
    try {
      String? code;
      if (image) {
        final bytes = await widget.chooseQr();
        if (bytes == null || !current()) return;
        code = await readDeviceImage(bytes);
        if (!current()) return;
        final yes = await confirmAction(
          context,
          'Nhận thiết bị từ ảnh QR?',
          'Mã này chỉ dùng được một lần. Sau khi nhận, bạn có thể chọn hồ sơ để gán thiết bị.',
          'Nhận thiết bị',
        );
        if (!yes) return;
      } else {
        final input = await askText(
          context,
          'Nhận thiết bị',
          'Mã nhận thiết bị',
        );
        if (input == null) return;
        code = enrollmentToken(input);
        if (code == null)
          throw const ApiError(
            400,
            'INVALID_CODE',
            'Mã nhận thiết bị phải có 43 ký tự.',
          );
      }
      if (current())
        await perform('POST', '/api/devices/claim', body: {'token': code});
    } catch (error) {
      if (current()) showError(context, error);
    } finally {
      if (mounted) setState(() => claiming = false);
    }
  }

  Future<void> assign(Json device) async {
    final bearer = widget.session.api.token;
    final yes = await confirmAction(
      context,
      'Gán thiết bị?',
      'Gán thiết bị ${device['serial_number']} cho hồ sơ ${widget.name}?',
      'Xác nhận gán',
    );
    if (!yes ||
        !mounted ||
        bearer == null ||
        bearer != widget.session.api.token)
      return;
    await perform(
      'POST',
      '/api/devices/${device['device_id']}/assignments',
      body: {'profileId': widget.profile},
    );
  }

  Future<void> revoke(Json grant) async {
    final yes = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Thu hồi quyền?'),
        content: Text('Ngừng chia sẻ hồ sơ với ${grant['email']}.'),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx, false),
            child: const Text('Hủy'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(ctx, true),
            child: const Text('Thu hồi'),
          ),
        ],
      ),
    );
    if (yes == true)
      await perform('DELETE', '$path/grants/${grant['viewer_user_id']}');
  }

  @override
  Widget build(BuildContext context) => DataView(
    future: data,
    retry: reload,
    builder: (value) {
      final result = object(value);
      final grants = objects(result['grants']);
      final monitoring = object(result['monitoring']);
      return ListView(
        padding: const EdgeInsets.all(24),
        children: [
          Align(
            alignment: Alignment.centerRight,
            child: IconButton(
              onPressed: reload,
              tooltip: 'Làm mới',
              icon: const Icon(Icons.refresh),
            ),
          ),
          if (widget.rights['MANAGE_PROFILE'] == true)
            OutlinedButton.icon(
              onPressed: () async {
                final name = await askText(
                  context,
                  'Sửa hồ sơ',
                  'Họ và tên',
                  initial: widget.name,
                );
                if (name != null) {
                  try {
                    await widget.session.call(
                      'PATCH',
                      path,
                      body: {'fullName': name},
                    );
                    if (mounted) widget.onRenamed?.call(name);
                  } catch (e) {
                    if (context.mounted) showError(context, e);
                  }
                }
              },
              icon: const Icon(Icons.edit_outlined),
              label: const Text('Đổi tên hồ sơ'),
            ),
          if (widget.rights['is_manager'] == true) ...[
            const SizedBox(height: 20),
            Text(
              'Chia sẻ và gia đình',
              style: Theme.of(context).textTheme.titleLarge,
            ),
            const Text('Liên kết gia đình không tự cấp quyền xem dữ liệu.'),
            Wrap(
              spacing: 12,
              children: [
                FilledButton.icon(
                  onPressed: () => grant(grants),
                  icon: const Icon(Icons.person_add_outlined),
                  label: const Text('Cấp quyền'),
                ),
                OutlinedButton(
                  onPressed: linkFamily,
                  child: const Text('Liên kết gia đình'),
                ),
              ],
            ),
            for (final g in grants)
              Card(
                child: Padding(
                  padding: const EdgeInsets.all(14),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        '${g['display_name']}',
                        style: Theme.of(context).textTheme.titleMedium,
                      ),
                      Text('${g['email']}'),
                      if (g['status'] == 'ACTIVE') ...[
                        const SizedBox(height: 8),
                        for (final (_, field, label) in _permissions)
                          if (g[field] == true) Text('• $label'),
                        Wrap(
                          spacing: 8,
                          children: [
                            TextButton.icon(
                              onPressed: () => grant(grants, g),
                              icon: const Icon(Icons.edit_outlined),
                              label: const Text('Sửa quyền'),
                            ),
                            TextButton.icon(
                              onPressed: () => revoke(g),
                              icon: const Icon(Icons.person_remove_outlined),
                              label: const Text('Thu hồi quyền'),
                            ),
                          ],
                        ),
                      ] else
                        const Text('Đã thu hồi quyền'),
                    ],
                  ),
                ),
              ),
          ],
          if (widget.rights['MANAGE_DEVICE'] == true) ...[
            const SizedBox(height: 24),
            Text(
              'Thiết bị và giám sát',
              style: Theme.of(context).textTheme.titleLarge,
            ),
            Wrap(
              spacing: 12,
              children: [
                OutlinedButton.icon(
                  onPressed: claiming ? null : () => claim(image: false),
                  icon: const Icon(Icons.keyboard_outlined),
                  label: const Text('Nhận bằng mã'),
                ),
                OutlinedButton.icon(
                  onPressed: claiming ? null : () => claim(image: true),
                  icon: const Icon(Icons.qr_code),
                  label: const Text('Chọn ảnh QR'),
                ),
                OutlinedButton(
                  onPressed: () => perform('POST', '$path/monitoring/start'),
                  child: const Text('Bật giám sát'),
                ),
                OutlinedButton(
                  onPressed: () => perform('POST', '$path/monitoring/stop'),
                  child: const Text('Dừng giám sát'),
                ),
              ],
            ),
            if (monitoring['assigned'] == true)
              ListTile(
                title: Text('Đang gán: ${monitoring['serial_number']}'),
                subtitle: Text('${monitoring['connection_state']}'),
                trailing: TextButton(
                  onPressed: () => perform(
                    'DELETE',
                    '/api/devices/${monitoring['device_id']}/assignment',
                  ),
                  child: const Text('Hủy gán'),
                ),
              ),
            const Text('Thiết bị bạn đang giữ:'),
            for (final device in objects(result['devices']))
              ListTile(
                title: Text('${device['serial_number']}'),
                subtitle: Text('${device['connection_state']}'),
                trailing: TextButton(
                  onPressed: monitoring['assigned'] == true
                      ? null
                      : () => assign(device),
                  child: const Text('Gán vào hồ sơ'),
                ),
              ),
          ],
          if (widget.rights['MANAGE_ALERT'] == true) ...[
            const SizedBox(height: 24),
            Text(
              'Quy tắc cảnh báo',
              style: Theme.of(context).textTheme.titleLarge,
            ),
            const Text(
              'Ngưỡng do người có thẩm quyền cấu hình. Không có ngưỡng mặc định.',
            ),
            Align(
              alignment: Alignment.centerLeft,
              child: FilledButton.icon(
                onPressed: editRule,
                icon: const Icon(Icons.add),
                label: const Text('Thêm quy tắc'),
              ),
            ),
            for (final rule in objects(result['rules']))
              Card(
                child: ListTile(
                  title: Text(
                    '${rule['metric']} • ${rule['enabled'] == true ? 'Bật' : 'Tắt'}',
                  ),
                  subtitle: Text(
                    '${rule['min_value'] ?? '—'} / ${rule['max_value'] ?? '—'} • duy trì ${rule['duration_seconds']} giây',
                  ),
                  trailing: IconButton(
                    onPressed: () => editRule(rule),
                    icon: const Icon(Icons.edit_outlined),
                  ),
                ),
              ),
          ],
        ],
      );
    },
  );
}
