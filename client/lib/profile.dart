import 'dart:async';
import 'dart:math' as math;

import 'package:material_ui/material_ui.dart';

import 'api.dart';
import 'session.dart';
import 'widgets.dart';
import 'event_list.dart';
import 'management.dart';

part 'history.dart';
part 'raw_page.dart';

class ProfileScreen extends StatefulWidget {
  final AppSession session;
  final Json profile;
  const ProfileScreen({
    super.key,
    required this.session,
    required this.profile,
  });
  @override
  State<ProfileScreen> createState() => _ProfileScreenState();
}

class _ProfileScreenState extends State<ProfileScreen> {
  late Future<dynamic> permissions;
  late String displayName;
  String get id => '${widget.profile['profile_id']}';
  @override
  void initState() {
    super.initState();
    displayName = '${widget.profile['full_name']}';
    reload();
  }

  void reload() => setState(() {
    permissions = widget.session.call('GET', '/api/profiles/$id/permissions');
  });
  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(
      title: Text(displayName),
      actions: [IconButton(onPressed: reload, icon: const Icon(Icons.refresh))],
    ),
    body: DataView(
      future: permissions,
      retry: reload,
      builder: (value) {
        final rights = object(value);
        final view = rights['VIEW_HEALTH'] == true;
        final tabs = <(String, Widget)>[
          if (view)
            (
              'Giám sát',
              MonitorPage(
                session: widget.session,
                profile: id,
                manage: rights['MANAGE_DEVICE'] == true,
              ),
            ),
          if (view)
            ('Lịch sử', HistoryPage(session: widget.session, profile: id)),
          if (view)
            ('Tín hiệu PPG', RawPage(session: widget.session, profile: id)),
          if (view)
            ('Cảnh báo', ProfileAlerts(session: widget.session, profile: id)),
          if (rights['is_manager'] == true ||
              rights['MANAGE_DEVICE'] == true ||
              rights['MANAGE_ALERT'] == true ||
              rights['MANAGE_PROFILE'] == true)
            (
              'Quản lý',
              ManagementPage(
                session: widget.session,
                profile: id,
                name: displayName,
                rights: rights,
                onRenamed: (name) => setState(() {
                  displayName = name;
                }),
              ),
            ),
        ];
        if (tabs.isEmpty)
          return const Center(
            child: Text(
              'Hồ sơ này chỉ được cấp quyền nhận thông báo. Bạn có thể xem ở mục Thông báo.',
            ),
          );
        return DefaultTabController(
          length: tabs.length,
          child: Column(
            children: [
              TabBar(
                isScrollable: true,
                tabs: tabs.map((tab) => Tab(text: tab.$1)).toList(),
              ),
              Expanded(
                child: TabBarView(children: tabs.map((tab) => tab.$2).toList()),
              ),
            ],
          ),
        );
      },
    ),
  );
}

const stateLabels = {
  'CURRENT': 'Đang nhận số đo',
  'OFFLINE': 'Thiết bị mất kết nối',
  'STALE': 'Dữ liệu đã cũ',
  'NO_CONTACT': 'Chưa có tiếp xúc cảm biến',
  'INVALID': 'Số đo không hợp lệ',
  'UNCERTAIN': 'Chất lượng chưa xác định',
  'STOPPED': 'Đã dừng giám sát',
  'NO_DATA': 'Đang chờ số đo',
  'UNASSIGNED': 'Chưa gán thiết bị',
  'CONNECTION_LOST': 'Đang kết nối lại realtime',
};

class MonitorPage extends StatefulWidget {
  final AppSession session;
  final String profile;
  final bool manage;
  const MonitorPage({
    super.key,
    required this.session,
    required this.profile,
    required this.manage,
  });
  @override
  State<MonitorPage> createState() => _MonitorPageState();
}

class _MonitorPageState extends State<MonitorPage> {
  Json? snapshot;
  Object? error;
  StreamSubscription<Json>? subscription;
  Timer? retry;
  Timer? watchdog;
  int backoff = 1;
  bool busy = false;
  @override
  void initState() {
    super.initState();
    connect();
  }

  void armWatchdog() {
    watchdog?.cancel();
    watchdog = Timer(const Duration(seconds: 5), () {
      if (mounted && error == null)
        disconnected(
          const ApiError(
            0,
            'STREAM_STALE',
            'Realtime chưa được cập nhật. Đang thử lại.',
          ),
        );
    });
  }

  @override
  void dispose() {
    retry?.cancel();
    watchdog?.cancel();
    unawaited(cancelMonitor());
    super.dispose();
  }

  Future<void> cancelMonitor() async {
    try {
      final cancellation = subscription?.cancel();
      subscription = null;
      await cancellation;
    } on ApiError catch (e) {
      // An async generator awaiting the socket can finish with a transport
      // error on its cancel future after the screen has already detached.
      if (e.code != 'STREAM_CLOSED' && e.code != 'STREAM_UNAVAILABLE') rethrow;
    }
  }

  Future<void> connect() async {
    retry?.cancel();
    await cancelMonitor();
    if (!mounted) return;
    try {
      final initial = object(
        await widget.session.call(
          'GET',
          '/api/profiles/${widget.profile}/measurements/latest',
        ),
      );
      if (!mounted) return;
      setState(() {
        snapshot = initial;
        error = null;
      });
      armWatchdog();
      subscription = widget.session.api
          .monitor(widget.profile)
          .listen(
            (data) {
              if (mounted)
                setState(() {
                  snapshot = data;
                  error = null;
                  backoff = 1;
                });
              armWatchdog();
            },
            onError: disconnected,
            onDone: () {
              if (mounted && retry == null && error == null)
                disconnected(
                  const ApiError(
                    0,
                    'STREAM_CLOSED',
                    'Kết nối realtime đã ngắt.',
                  ),
                );
            },
          );
    } catch (e) {
      disconnected(e);
    }
  }

  void disconnected(Object e) {
    if (!mounted) return;
    setState(() {
      snapshot = null;
      error = e;
    });
    watchdog?.cancel();
    if (e is ApiError && e.status == 401) {
      widget.session.invalidate();
      return;
    }
    if (e is ApiError && e.status == 403) {
      widget.session.healthPermissionRevoked(e.message);
      return;
    }
    retry?.cancel();
    retry = Timer(Duration(seconds: backoff), () {
      retry = null;
      connect();
    });
    backoff = math.min(30, backoff * 2);
  }

  Future<void> command(bool start) async {
    setState(() => busy = true);
    try {
      await widget.session.call(
        'POST',
        '/api/profiles/${widget.profile}/monitoring/${start ? 'start' : 'stop'}',
      );
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(
            content: Text('Đã gửi yêu cầu. Đang chờ thiết bị xác nhận.'),
          ),
        );
      }
    } catch (e) {
      if (mounted) showError(context, e);
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    if (error != null) return ErrorPanel(error: error, retry: connect);
    if (snapshot == null)
      return const Center(child: CircularProgressIndicator());
    final state = '${snapshot!['data_state']}';
    final live = object(snapshot!['live_measurement']);
    final monitoring = object(snapshot!['monitoring']);
    final current = state == 'CURRENT';
    final session = object(monitoring['session']);
    final pending = object(monitoring['pending_command']);
    final active = session['state'] == 'ACTIVE';
    final metricWidth = MediaQuery.sizeOf(context).width < 700
        ? MediaQuery.sizeOf(context).width - 48
        : 280.0;
    return ListView(
      padding: const EdgeInsets.all(24),
      children: [
        Card(
          color: current
              ? Theme.of(context).colorScheme.primaryContainer
              : Theme.of(context).colorScheme.surfaceContainerHighest,
          child: ListTile(
            leading: Icon(current ? Icons.sensors : Icons.sensors_off),
            title: Text(stateLabels[state] ?? state),
            subtitle: Text(
              monitoring['firmware_version']?.toString().startsWith(
                        'SIMULATOR',
                      ) ==
                      true
                  ? 'Thiết bị mô phỏng • dữ liệu tổng hợp'
                  : 'Cập nhật theo kết nối và chất lượng số đo',
            ),
          ),
        ),
        const SizedBox(height: 20),
        Wrap(
          spacing: 16,
          runSpacing: 16,
          children: [
            MetricCard(
              width: metricWidth,
              label: 'Nhịp tim',
              value: current ? number(live['heart_rate']) : '—',
              unit: 'bpm',
              icon: Icons.favorite_outline,
            ),
            MetricCard(
              width: metricWidth,
              label: 'SpO2',
              value: current ? number(live['spo2']) : '—',
              unit: '%',
              icon: Icons.water_drop_outlined,
            ),
          ],
        ),
        const SizedBox(height: 20),
        Text(
          'Lần đo mới nhất: ${displayTime(object(snapshot!['latest_measurement'])['measured_at'])}',
        ),
        Text('Thiết bị: ${monitoring['serial_number'] ?? 'Chưa gán'}'),
        Text('Kết nối gần nhất: ${displayTime(monitoring['last_seen_at'])}'),
        Text('Phiên giám sát: ${session['state'] ?? 'Chưa có'}'),
        if (pending.isNotEmpty)
          Padding(
            padding: const EdgeInsets.symmetric(vertical: 16),
            child: Text(
              'Đang chờ xác nhận ${pending['command_type']} • hết hạn ${displayTime(pending['expires_at'])}',
            ),
          ),
        if (widget.manage)
          Padding(
            padding: const EdgeInsets.only(top: 20),
            child: Wrap(
              spacing: 12,
              children: [
                FilledButton.icon(
                  onPressed:
                      busy ||
                          pending.isNotEmpty ||
                          active ||
                          monitoring['connection_state'] != 'ONLINE'
                      ? null
                      : () => command(true),
                  icon: const Icon(Icons.play_arrow),
                  label: const Text('Bật giám sát'),
                ),
                OutlinedButton.icon(
                  onPressed: busy || pending.isNotEmpty || !active
                      ? null
                      : () => command(false),
                  icon: const Icon(Icons.stop),
                  label: const Text('Dừng giám sát'),
                ),
              ],
            ),
          ),
      ],
    );
  }
}

class MetricCard extends StatelessWidget {
  final String label, value, unit;
  final IconData icon;
  final double width;
  const MetricCard({
    super.key,
    required this.label,
    required this.value,
    required this.unit,
    required this.icon,
    this.width = 280,
  });
  @override
  Widget build(BuildContext context) => SizedBox(
    width: width,
    child: Card(
      child: Padding(
        padding: const EdgeInsets.all(24),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Icon(icon, color: Theme.of(context).colorScheme.primary),
            const SizedBox(height: 12),
            Text(label),
            const SizedBox(height: 8),
            Text(
              '$value $unit',
              style: Theme.of(context).textTheme.headlineMedium,
            ),
          ],
        ),
      ),
    ),
  );
}

class SignalChart extends StatelessWidget {
  final List<Json> points;
  final String field, label;
  final bool raw;
  const SignalChart({
    super.key,
    required this.points,
    required this.field,
    required this.label,
    this.raw = false,
  });
  @override
  Widget build(BuildContext context) => Card(
    child: Padding(
      padding: const EdgeInsets.all(16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(label, style: Theme.of(context).textTheme.titleMedium),
          const SizedBox(height: 12),
          SizedBox(
            height: 150,
            width: double.infinity,
            child: CustomPaint(
              painter: _SignalPainter(
                points,
                field,
                Theme.of(context).colorScheme.primary,
                raw,
              ),
            ),
          ),
          if (!raw && points.isNotEmpty)
            Text(
              '${displayTime(points.first['measured_at'])}  →  ${displayTime(points.last['measured_at'])}',
              style: Theme.of(context).textTheme.bodySmall,
            ),
        ],
      ),
    ),
  );
}

class _SignalPainter extends CustomPainter {
  final List<Json> points;
  final String field;
  final Color color;
  final bool raw;
  _SignalPainter(this.points, this.field, this.color, this.raw);
  @override
  void paint(Canvas canvas, Size size) {
    final observed = points
        .where(
          (p) =>
              p[field] is num &&
              (raw || p['quality'] == 'VALID' && p['contact_detected'] == true),
        )
        .toList();
    if (observed.isEmpty) return;
    final ys = observed.map((p) => (p[field] as num).toDouble()).toList();
    double low = ys.reduce(math.min), high = ys.reduce(math.max);
    if (low == high) {
      low -= 1;
      high += 1;
    }
    final times = points
        .map(
          (p) =>
              DateTime.tryParse('${p['measured_at']}')
                  ?.millisecondsSinceEpoch ??
              0,
        )
        .toList();
    final first = times.isEmpty ? 0 : times.first;
    final span = math.max(
      1,
      times.isEmpty ? points.length - 1 : times.last - first,
    );
    final paint = Paint()
      ..color = color
      ..strokeWidth = 2
      ..style = PaintingStyle.stroke;
    final grid = Paint()
      ..color = color.withValues(alpha: .12)
      ..strokeWidth = 1;
    for (int row = 0; row < 4; row++) {
      final y = size.height * row / 3;
      canvas.drawLine(Offset(0, y), Offset(size.width, y), grid);
    }
    Offset? previous;
    int? previousTime;
    for (int i = 0; i < points.length; i++) {
      final p = points[i];
      if (p[field] is! num ||
          (!raw &&
              (p['quality'] != 'VALID' || p['contact_detected'] != true))) {
        previous = null;
        continue;
      }
      final time = raw ? i : times[i];
      final x = raw
          ? i / math.max(1, points.length - 1) * size.width
          : (time - first) / span * size.width;
      final y =
          size.height -
          ((p[field] as num).toDouble() - low) / (high - low) * size.height;
      final point = Offset(x, y);
      if (previous != null &&
          (raw || previousTime != null && time - previousTime <= 5000))
        canvas.drawLine(previous, point, paint);
      canvas.drawCircle(point, 2, Paint()..color = color);
      previous = point;
      previousTime = time;
    }
  }

  @override
  bool shouldRepaint(covariant _SignalPainter old) =>
      old.points != points || old.field != field || old.color != color;
}

class RawPage extends StatefulWidget {
  final AppSession session;
  final String profile;
  const RawPage({super.key, required this.session, required this.profile});
  @override
  State<RawPage> createState() => _RawPageState();
}

class ProfileAlerts extends StatefulWidget {
  final AppSession session;
  final String profile;
  const ProfileAlerts({
    super.key,
    required this.session,
    required this.profile,
  });
  @override
  State<ProfileAlerts> createState() => _ProfileAlertsState();
}

class _ProfileAlertsState extends State<ProfileAlerts> {
  bool onlyActive = true;
  int revision = 0;

  @override
  Widget build(BuildContext context) => Column(
    children: [
      SwitchListTile(
        title: const Text('Chỉ cảnh báo đang mở'),
        value: onlyActive,
        onChanged: (v) => setState(() => onlyActive = v),
        secondary: IconButton(
          onPressed: () => setState(() => revision++),
          icon: const Icon(Icons.refresh),
        ),
      ),
      Expanded(
        child: EventList(
          key: ValueKey(revision),
          session: widget.session,
          path: '/api/profiles/${widget.profile}/alerts',
          filters: {if (onlyActive) 'state': 'ACTIVE'},
          empty: 'Không có cảnh báo trong danh sách này.',
          tile: (a) {
            final rule = object(a['rule_snapshot']);
            final active = a['lifecycle_state'] == 'ACTIVE';
            final heart = rule['metric'] == 'HEART_RATE';
            final unit = heart ? 'bpm' : '%';
            return Card(
              child: ExpansionTile(
                key: ValueKey(a['alert_id']),
                title: Text(alertLabel('${a['event_type']}')),
                subtitle: Text(
                  '${displayTime(a['triggered_at'])} • ${active ? 'Đang mở' : 'Đã kết thúc'}',
                ),
                children: [
                  if (!active)
                    ListTile(
                      title: Text(
                        'Kết thúc lúc ${displayTime(a['cleared_at'])}',
                      ),
                      subtitle: Text(clearedReason(a['clear_reason'])),
                    ),
                  if (rule.isNotEmpty)
                    ListTile(
                      title: Text(
                        '${heart ? 'Nhịp tim' : 'SpO2'} khi cảnh báo · ${number(rule['trigger_value'])} $unit',
                      ),
                      subtitle: Text(
                        [
                          if (rule['min_value'] != null)
                            'Ngưỡng dưới ${number(rule['min_value'])} $unit',
                          if (rule['max_value'] != null)
                            'Ngưỡng trên ${number(rule['max_value'])} $unit',
                          'Duy trì ${rule['duration_seconds']} giây • Quy tắc phiên bản ${rule['version']}',
                        ].join('\n'),
                      ),
                    ),
                  if (active && rule.isEmpty)
                    ListTile(
                      title: Text(
                        'Ghi nhận lúc ${displayTime(a['triggered_at'])}',
                      ),
                    ),
                ],
              ),
            );
          },
        ),
      ),
    ],
  );
}
