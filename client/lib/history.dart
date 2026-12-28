part of 'profile.dart';

class HistoryWindow {
  final DateTime from, to;
  HistoryWindow(DateTime start, DateTime end)
    : from = start.toUtc(),
      to = end.toUtc() {
    if (!from.isBefore(to) || to.difference(from) > const Duration(days: 31)) {
      throw const ApiError(0, 'RANGE', 'Chọn khoảng thời gian tối đa 31 ngày.');
    }
  }

  factory HistoryWindow.days(DateTimeRange days, DateTime now) {
    final first = DateTime(days.start.year, days.start.month, days.start.day);
    final afterLast = DateTime(days.end.year, days.end.month, days.end.day + 1);
    return HistoryWindow(first, afterLast.isAfter(now) ? now : afterLast);
  }

  Map<String, String> get query => {
    'from': from.toIso8601String(),
    'to': to.toIso8601String(),
  };
  (String, String) get interval {
    final span = to.difference(from);
    if (span <= const Duration(hours: 1)) return ('MINUTE', 'phút');
    if (span <= const Duration(days: 1)) return ('FIFTEEN_MINUTES', '15 phút');
    return ('HOUR', 'giờ');
  }
}

class HistoryPage extends StatefulWidget {
  final AppSession session;
  final String profile;
  const HistoryPage({super.key, required this.session, required this.profile});
  @override
  State<HistoryPage> createState() => _HistoryPageState();
}

class _HistoryPageState extends State<HistoryPage> {
  int hours = 24;
  DateTimeRange? selected;
  late Future<List<dynamic>> data;
  late HistoryWindow window;
  String get path => '/api/profiles/${widget.profile}';

  @override
  void initState() {
    super.initState();
    reload();
  }

  @override
  void didUpdateWidget(HistoryPage oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.profile != oldWidget.profile ||
        widget.session != oldWidget.session)
      reload();
  }

  void reload() {
    final now = DateTime.now().toUtc();
    final range = selected == null
        ? HistoryWindow(now.subtract(Duration(hours: hours)), now)
        : HistoryWindow.days(selected!, now);
    setState(() {
      window = range;
      data = Future.wait([
        widget.session.call('GET', '$path/statistics', query: range.query),
        widget.session.call(
          'GET',
          '$path/statistics/buckets',
          query: {...range.query, 'bucket': range.interval.$1},
        ),
      ], eagerError: true);
      // A quick 403 may close this route before FutureBuilder subscribes.
      // Keep the original future for its error panel while mounted.
      data.ignore();
    });
  }

  Future<void> chooseDays() async {
    final days = await showDateRangePicker(
      context: context,
      firstDate: DateTime(1970),
      lastDate: DateTime.now(),
      initialDateRange: selected,
      helpText: 'Chọn tối đa 31 ngày',
      saveText: 'Áp dụng',
    );
    if (days == null || !mounted) return;
    try {
      HistoryWindow.days(days, DateTime.now());
      selected = days;
      reload();
    } on ApiError catch (error) {
      showError(context, error);
    }
  }

  @override
  Widget build(BuildContext context) => Column(
    children: [
      Padding(
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
        child: Wrap(
          crossAxisAlignment: WrapCrossAlignment.center,
          spacing: 6,
          children: [
            for (final preset in const {
              1: '1 giờ',
              24: '24 giờ',
              168: '7 ngày',
            }.entries)
              ChoiceChip(
                label: Text(preset.value),
                showCheckmark: false,
                selected: selected == null && hours == preset.key,
                onSelected: (_) {
                  selected = null;
                  hours = preset.key;
                  reload();
                },
              ),
            IconButton(
              tooltip: 'Chọn ngày',
              isSelected: selected != null,
              onPressed: chooseDays,
              icon: const Icon(Icons.date_range),
            ),
            IconButton(
              tooltip: 'Làm mới lịch sử',
              onPressed: reload,
              icon: const Icon(Icons.refresh),
            ),
          ],
        ),
      ),
      Expanded(
        child: DataView(
          future: data,
          retry: reload,
          builder: (value) {
            final stats = object(value[0]);
            final series = objects(object(value[1])['items']);
            final theme = Theme.of(context);
            return SingleChildScrollView(
              key: ObjectKey(window),
              padding: const EdgeInsets.fromLTRB(16, 4, 16, 24),
              child: Center(
                child: ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: 1100),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      Text(
                        '${displayTime(window.from)} – ${displayTime(window.to)}',
                        style: theme.textTheme.bodySmall,
                      ),
                      const SizedBox(height: 12),
                      Text(
                        '${stats['valid_count']} / ${stats['observed_count']} mẫu hợp lệ',
                        style: theme.textTheme.titleLarge,
                      ),
                      if (stats['observed_count'] == 0)
                        const Text('Chưa có số đo trong khoảng này.')
                      else ...[
                        Text(
                          'Đã loại ${stats['excluded_count']} mẫu khi tính trung bình.',
                        ),
                        const SizedBox(height: 12),
                        if (stats['valid_count'] == 0)
                          const Text('Chưa có số đo hợp lệ trong khoảng này.')
                        else ...[
                          Text('Trung bình theo từng ${window.interval.$2}'),
                          const Text('Khoảng trống là lúc thiếu mẫu hợp lệ.'),
                          const SizedBox(height: 8),
                          LayoutBuilder(
                            builder: (context, box) {
                              final charts = [
                                for (final metric in const [
                                  ('heart_rate', 'Nhịp tim', 'bpm'),
                                  ('spo2', 'SpO2', '%'),
                                ])
                                  _TrendCard(
                                    window: window,
                                    stats: stats,
                                    series: series,
                                    metric: metric,
                                  ),
                              ];
                              if (box.maxWidth < 700)
                                return Column(children: charts);
                              return Row(
                                children: [
                                  for (final chart in charts)
                                    Expanded(child: chart),
                                ],
                              );
                            },
                          ),
                        ],
                        const SizedBox(height: 18),
                        _HistoryDetails(
                          session: widget.session,
                          path: path,
                          window: window,
                        ),
                      ],
                    ],
                  ),
                ),
              ),
            );
          },
        ),
      ),
    ],
  );
}

class _TrendCard extends StatelessWidget {
  final HistoryWindow window;
  final Json stats;
  final List<Json> series;
  final (String, String, String) metric;
  const _TrendCard({
    required this.window,
    required this.stats,
    required this.series,
    required this.metric,
  });

  @override
  Widget build(BuildContext context) {
    final (field, name, unit) = metric;
    final theme = Theme.of(context);
    final color = field == 'heart_rate'
        ? theme.colorScheme.primary
        : theme.colorScheme.tertiary;
    final mean = '${field}_avg';
    final width = switch (window.interval.$1) {
      'MINUTE' => const Duration(minutes: 1),
      'FIFTEEN_MINUTES' => const Duration(minutes: 15),
      _ => const Duration(hours: 1),
    };
    final points = <(int, double, double)>[];
    for (final item in series) {
      final start = DateTime.tryParse('${item['bucket_start']}');
      final value = item[mean];
      if (start == null || value is! num || item['valid_count'] == 0) continue;
      final end = start.add(width);
      if (!start.isBefore(window.to) || !end.isAfter(window.from)) continue;
      final left = start.isBefore(window.from) ? window.from : start;
      final right = end.isAfter(window.to) ? window.to : end;
      final fraction =
          (left.difference(window.from).inMicroseconds +
              right.difference(left).inMicroseconds / 2) /
          window.to.difference(window.from).inMicroseconds;
      points.add((start.millisecondsSinceEpoch, fraction, value.toDouble()));
    }
    final values = points.map((point) => point.$3);
    final low = values.isEmpty ? 0.0 : values.reduce(math.min);
    final high = values.isEmpty ? 0.0 : values.reduce(math.max);
    String tick(DateTime instant) {
      final local = instant.toLocal();
      String pad(int value) => value.toString().padLeft(2, '0');
      final time = '${pad(local.hour)}:${pad(local.minute)}';
      return window.to.difference(window.from) < const Duration(days: 1)
          ? time
          : '${pad(local.day)}/${pad(local.month)} $time';
    }

    return Card(
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Wrap(
              alignment: WrapAlignment.spaceBetween,
              spacing: 8,
              children: [
                Text(name, style: theme.textTheme.titleMedium),
                Text(
                  '${number(stats[mean])} $unit',
                  style: theme.textTheme.titleMedium?.copyWith(color: color),
                ),
              ],
            ),
            Text(
              'Thấp nhất ${number(stats['${field}_min'])}   •   Cao nhất ${number(stats['${field}_max'])}',
              style: theme.textTheme.bodySmall,
            ),
            const SizedBox(height: 10),
            if (points.isEmpty)
              const Text('Chưa có dữ liệu biểu đồ.')
            else
              Row(
                children: [
                  SizedBox(
                    height: 106,
                    child: Column(
                      mainAxisAlignment: low == high
                          ? MainAxisAlignment.center
                          : MainAxisAlignment.spaceBetween,
                      children: [
                        Text(number(high), style: theme.textTheme.labelSmall),
                        if (low != high)
                          Text(number(low), style: theme.textTheme.labelSmall),
                      ],
                    ),
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: CustomPaint(
                      size: const Size(double.infinity, 92),
                      painter: _TrendPainter(
                        points,
                        low,
                        high,
                        width.inMilliseconds,
                        color,
                      ),
                    ),
                  ),
                ],
              ),
            Wrap(
              alignment: WrapAlignment.spaceBetween,
              children: [
                Text(tick(window.from), style: theme.textTheme.labelSmall),
                Text(tick(window.to), style: theme.textTheme.labelSmall),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

class _TrendPainter extends CustomPainter {
  final List<(int, double, double)> points;
  final double low, high;
  final int step;
  final Color color;
  _TrendPainter(this.points, this.low, this.high, this.step, this.color);
  @override
  void paint(Canvas canvas, Size size) {
    final grid = Paint()..color = color.withValues(alpha: .16);
    for (int i = 0; i <= 4; i++) {
      final y = i * size.height / 4;
      canvas.drawLine(Offset(0, y), Offset(size.width, y), grid);
    }
    final pen = Paint()
      ..color = color
      ..strokeWidth = 2;
    Offset? previous;
    int? last;
    for (final (time, x, value) in points) {
      final y = high == low ? .5 : (high - value) / (high - low);
      final point = Offset(size.width * x, size.height * y);
      if (previous != null && last != null && time - last == step)
        canvas.drawLine(previous, point, pen);
      canvas.drawCircle(point, 2, pen);
      previous = point;
      last = time;
    }
  }

  @override
  bool shouldRepaint(_TrendPainter old) =>
      points != old.points || color != old.color || step != old.step;
}

class _HistoryDetails extends StatefulWidget {
  final AppSession session;
  final String path;
  final HistoryWindow window;
  const _HistoryDetails({
    required this.session,
    required this.path,
    required this.window,
  });
  @override
  State<_HistoryDetails> createState() => _HistoryDetailsState();
}

class _HistoryDetailsState extends State<_HistoryDetails> {
  final cursors = <Map<String, String>>[{}];
  late Future<dynamic> page;
  final top = GlobalKey();
  bool changing = false;

  @override
  void initState() {
    super.initState();
    fetch();
  }

  void fetch() {
    page = widget.session.call(
      'GET',
      '${widget.path}/measurements',
      query: {...widget.window.query, 'limit': '50', ...cursors.last},
    );
    page.ignore();
  }

  void change(Map<String, String>? cursor) {
    if (changing) return;
    changing = true;
    setState(() {
      if (cursor == null) {
        cursors.removeLast();
      } else {
        cursors.add(cursor);
      }
      fetch();
    });
    WidgetsBinding.instance.addPostFrameCallback((_) {
      changing = false;
      final target = top.currentContext;
      if (mounted && target != null) {
        Scrollable.of(
          target,
          axis: Axis.vertical,
        ).position.ensureVisible(target.findRenderObject()!);
      }
    });
  }

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      Text(
        'Chi tiết số đo · Trang ${cursors.length}',
        key: top,
        style: Theme.of(context).textTheme.titleMedium,
      ),
      DataView(
        future: page,
        retry: () => setState(fetch),
        builder: (value) {
          final response = object(value);
          final items = objects(response['items']);
          final next = object(response['next_cursor']);
          final validNext =
              response['has_more'] == true &&
              next['beforeTime'] is String &&
              next['beforeId'] is String;
          final chronological = items.reversed.toList();
          Widget navigation() => Wrap(
            alignment: WrapAlignment.spaceBetween,
            children: [
              if (cursors.length > 1)
                TextButton.icon(
                  onPressed: () => change(null),
                  icon: const Icon(Icons.chevron_left),
                  label: const Text('Mới hơn'),
                ),
              if (validNext)
                TextButton.icon(
                  onPressed: () => change({
                    'beforeTime': next['beforeTime'],
                    'beforeId': next['beforeId'],
                  }),
                  icon: const Icon(Icons.chevron_right),
                  label: const Text('Cũ hơn'),
                ),
            ],
          );
          return Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              navigation(),
              if (items.isEmpty) const Text('Trang này không có số đo.'),
              if (items.any(
                (p) => p['quality'] == 'VALID' && p['contact_detected'] == true,
              ))
                ExpansionTile(
                  key: ValueKey(cursors.length),
                  title: const Text('Biểu đồ từng mẫu trên trang'),
                  children: [
                    SignalChart(
                      points: chronological,
                      field: 'heart_rate',
                      label: 'Nhịp tim (bpm)',
                    ),
                    SignalChart(
                      points: chronological,
                      field: 'spo2',
                      label: 'SpO2 (%)',
                    ),
                  ],
                ),
              for (final point in items)
                ListTile(
                  contentPadding: EdgeInsets.zero,
                  title: Text(
                    '${number(point['heart_rate'])} bpm • ${number(point['spo2'])}%',
                  ),
                  subtitle: Text(
                    '${displayTime(point['measured_at'])} • ${quality(point)}',
                  ),
                ),
              if (items.length > 5) navigation(),
            ],
          );
        },
      ),
    ],
  );

  String quality(Json point) {
    if (point['contact_detected'] != true) return 'Không tiếp xúc';
    return switch (point['quality']) {
      'VALID' => 'Hợp lệ',
      'UNCERTAIN' => 'Chưa chắc chắn',
      _ => 'Không hợp lệ',
    };
  }
}
