part of 'profile.dart';

class _RawPageState extends State<RawPage> {
  final scroll = ScrollController();
  late Future<Json> data;
  Json? samples;
  Object? sampleError;
  ApiError? denied;
  int revision = 0;
  int? selected;
  bool reading = false, expanded = false;

  String get root => '/api/profiles/${widget.profile}';

  @override
  void initState() {
    super.initState();
    data = latest();
  }

  @override
  void didUpdateWidget(RawPage oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.profile != oldWidget.profile ||
        widget.session != oldWidget.session) {
      reset();
      expanded = false;
      data = latest();
    }
  }

  @override
  void dispose() {
    scroll.dispose();
    super.dispose();
  }

  void reset() {
    revision++;
    samples = null;
    selected = null;
    sampleError = null;
    denied = null;
    reading = false;
  }

  Future<Json> latest() async {
    final ticket = revision;
    final latest = object(
      await widget.session.call('GET', '$root/measurements/latest'),
    );
    final session = object(
      object(latest['monitoring'])['session'],
    )['session_id'];
    if (!mounted || ticket != revision || session == null) return {};
    return page('$session');
  }

  Future<Json> page(
    String session, {
    String? recording,
    int? after,
    int? before,
  }) async {
    return object(
      await widget.session.call(
        'GET',
        '$root/ppg/page',
        query: {
          'sessionId': session,
          'limit': '25',
          if (recording != null) 'recordingId': recording,
          if (after != null) 'afterSequence': '$after',
          if (before != null) 'beforeSequence': '$before',
        },
      ),
    );
  }

  void reload() => setState(() {
    reset();
    expanded = false;
    data = latest();
  });

  void navigate(Json record, String recording, {int? after, int? before}) {
    setState(() {
      reset();
      expanded = true;
      data = page(
        record['session_id'] as String,
        recording: recording,
        after: after,
        before: before,
      );
    });
  }

  Future<void> showChunk(Json chunk) async {
    reset();
    final ticket = revision;
    final access = widget.session.accessRevision;
    setState(() {
      selected = chunk['chunk_sequence'] as int;
      reading = true;
    });
    if (scroll.hasClients) scroll.jumpTo(0);
    try {
      final value = object(
        await widget.session.call(
          'GET',
          '$root/ppg/chunks/${chunk['chunk_id']}/samples',
        ),
      );
      if (!mounted ||
          ticket != revision ||
          access != widget.session.accessRevision)
        return;
      if (value['chunk_id'] != chunk['chunk_id'] ||
          value['checksum'] != chunk['checksum'] ||
          objects(value['samples']).length != chunk['sample_count']) {
        throw const ApiError(
          0,
          'PPG_MISMATCH',
          'Dữ liệu không khớp với khối đã chọn. Hãy tải lại.',
        );
      }
      setState(() {
        reading = false;
        samples = value;
      });
    } catch (e) {
      if (!mounted || ticket != revision) return;
      setState(() {
        reading = false;
        if (e is ApiError && (e.status == 401 || e.status == 403)) {
          reset();
          denied = e;
        } else {
          sampleError = e;
        }
      });
    }
  }

  String status(Json record) => switch (record['completeness']) {
    'COMPLETE' => 'Đã nhận đủ các khối',
    'MISSING_CHUNKS' => '${record['unavailable_chunks']} khối chưa có dữ liệu',
    'INCONSISTENT' => 'Số mẫu không khớp với bản tin kết thúc',
    _ => 'Chưa nhận bản tin kết thúc',
  };

  Widget chunkTile(Json chunk) {
    final stored = chunk['storage_state'] == 'STORED';
    final label = switch (chunk['storage_state']) {
      'STORED' => 'Đã lưu',
      'PENDING' => 'Đang lưu',
      'FAILED' => 'Lưu thất bại',
      _ => 'Thiếu dữ liệu',
    };
    return ListTile(
      key: ValueKey(chunk['chunk_id']),
      selected: selected == chunk['chunk_sequence'],
      title: Text(
        'Khối ${chunk['chunk_sequence']}${stored ? " • ${chunk['sample_count']} mẫu" : ""}',
      ),
      subtitle: Text(label),
      trailing: Icon(stored ? Icons.show_chart : Icons.warning_amber),
      onTap: stored ? () => showChunk(chunk) : null,
    );
  }

  Widget displayPage(Json record) {
    if (record['recording_id'] == null) {
      return const Center(
        child: Text('Phiên này chưa có tín hiệu PPG được lưu.'),
      );
    }
    final chunks = objects(record['chunks']);
    final recording = record['recording_id'] as String;
    final previous = record['previous_recording_id'] as String?;
    final next = record['next_recording_id'] as String?;
    final first = chunks.isEmpty ? null : chunks.first['chunk_sequence'] as int;
    final last = chunks.isEmpty ? null : chunks.last['chunk_sequence'] as int;
    return Column(
      children: [
        if (previous != null || next != null)
          Row(
            mainAxisAlignment: MainAxisAlignment.center,
            children: [
              IconButton(
                tooltip: 'Bản ghi trước',
                icon: const Icon(Icons.skip_previous),
                onPressed: previous == null
                    ? null
                    : () => navigate(record, previous),
              ),
              Flexible(
                child: Text(
                  'Bản ghi ${record['recording_number']} / ${record['recording_count']}',
                ),
              ),
              IconButton(
                tooltip: 'Bản ghi sau',
                icon: const Icon(Icons.skip_next),
                onPressed: next == null ? null : () => navigate(record, next),
              ),
            ],
          ),
        Expanded(
          child: ListView(
            controller: scroll,
            padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
            children: [
              if (reading) const LinearProgressIndicator(),
              if (sampleError != null) Text(friendlyError(sampleError)),
              if (samples != null) ...[
                Text(
                  'Tín hiệu khối $selected',
                  style: Theme.of(context).textTheme.titleMedium,
                ),
                for (final field in ['red', 'ir'])
                  SignalChart(
                    points: objects(samples!['samples']),
                    field: field,
                    label: '${field.toUpperCase()} — ADC thô',
                    raw: true,
                  ),
              ],
              ExpansionTile(
                key: ValueKey('$recording-$first'),
                initiallyExpanded: expanded,
                onExpansionChanged: (open) => expanded = open,
                title: Text(
                  '${record['sample_rate_hz']} Hz • ${record['total_sample_count']} mẫu đã lưu',
                ),
                subtitle: Text(
                  '${displayTime(record['start_time'])} • ${status(record)}',
                ),
                children: [
                  if (chunks.isEmpty)
                    const Text('Bản ghi chưa có khối tín hiệu.'),
                  for (final chunk in chunks) chunkTile(chunk),
                ],
              ),
            ],
          ),
        ),
        if (chunks.isNotEmpty)
          SafeArea(
            top: false,
            child: Row(
              mainAxisAlignment: MainAxisAlignment.center,
              children: [
                IconButton(
                  tooltip: 'Trang khối trước',
                  icon: const Icon(Icons.chevron_left),
                  onPressed: record['has_previous'] == true
                      ? () => navigate(record, recording, before: first)
                      : null,
                ),
                Flexible(
                  child: Text(
                    'Khối $first–$last • ${record['chunk_count']} khối',
                    textAlign: TextAlign.center,
                  ),
                ),
                IconButton(
                  tooltip: 'Trang khối sau',
                  icon: const Icon(Icons.chevron_right),
                  onPressed: record['has_next'] == true
                      ? () => navigate(record, recording, after: last)
                      : null,
                ),
              ],
            ),
          ),
      ],
    );
  }

  @override
  Widget build(BuildContext context) => Column(
    children: [
      ListTile(
        title: const Text('RED/IR theo phiên gần nhất'),
        trailing: IconButton(
          tooltip: 'Tải lại tín hiệu',
          onPressed: reload,
          icon: const Icon(Icons.refresh),
        ),
      ),
      Expanded(
        child: denied != null
            ? ErrorPanel(error: denied, retry: reload)
            : DataView(
                future: data,
                retry: reload,
                builder: (value) => displayPage(object(value)),
              ),
      ),
    ],
  );
}
