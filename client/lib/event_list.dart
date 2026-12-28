import 'package:flutter/foundation.dart' show mapEquals;
import 'package:material_ui/material_ui.dart';

import 'api.dart';
import 'session.dart';
import 'widgets.dart';

String alertLabel(String type) => switch (type) {
  'PHYSIOLOGICAL' => 'Chỉ số vượt quy tắc đã cấu hình',
  'NO_CONTACT' => 'Thiết bị mất tiếp xúc',
  'OFFLINE' => 'Thiết bị mất kết nối',
  _ => type,
};

String clearedReason(Object? reason) => switch (reason) {
  'RETURNED_TO_RANGE' => 'Chỉ số trở lại khoảng đã cấu hình',
  'OBSERVATION_GAP' => 'Có khoảng trống giữa các lần đo',
  'STALE_DATA' => 'Số đo đã quá cũ',
  'RULE_CHANGED' => 'Quy tắc đã thay đổi',
  'CONTACT_RESTORED' => 'Thiết bị đã tiếp xúc trở lại',
  'DEVICE_OFFLINE' => 'Thiết bị mất kết nối',
  'CONNECTION_RESTORED' => 'Đã kết nối lại',
  'MONITORING_STOPPED' => 'Đã dừng giám sát',
  'DEVICE_UNASSIGNED' => 'Đã gỡ thiết bị khỏi hồ sơ',
  'NEW_SESSION' || 'MONITORING_STARTED' => 'Đã bắt đầu phiên mới',
  'STOP_TIMEOUT' => 'Lệnh dừng quá hạn',
  'DATA_UNAVAILABLE' => 'Thiếu số đo hợp lệ',
  _ => 'Không có thông tin về lý do kết thúc',
};

class EventList extends StatefulWidget {
  final AppSession session;
  final String path, empty;
  final Map<String, String> filters;
  final int revision;
  final Widget Function(Json) tile;
  const EventList({
    super.key,
    required this.session,
    required this.path,
    required this.filters,
    required this.empty,
    required this.tile,
    this.revision = 0,
  });

  @override
  State<EventList> createState() => _EventListState();
}

class _EventListState extends State<EventList> {
  final cursors = <Map<String, String>>[{}];
  late Future<dynamic> page;

  @override
  void initState() {
    super.initState();
    fetch();
  }

  @override
  void didUpdateWidget(EventList oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.session != widget.session ||
        oldWidget.path != widget.path ||
        !mapEquals(oldWidget.filters, widget.filters)) {
      cursors.removeRange(1, cursors.length);
      fetch();
    } else if (oldWidget.revision != widget.revision) {
      fetch();
    }
  }

  void fetch() {
    page = widget.session.call(
      'GET',
      widget.path,
      query: {'limit': '50', ...widget.filters, ...cursors.last},
    );
    // Revocation may remove the view before the next build subscribes.
    page.ignore();
  }

  @override
  Widget build(BuildContext context) {
    final current = page;
    void change(Map<String, String>? next) {
      if (current != page) return;
      setState(() {
        if (next == null) {
          cursors.removeLast();
        } else {
          cursors.add(next);
        }
        fetch();
      });
    }

    return DataView(
      future: current,
      retry: () => setState(fetch),
      builder: (value) {
        final response = object(value);
        final items = objects(response['items']);
        final next = object(response['next_cursor']);
        final more =
            response['has_more'] == true &&
            next['beforeTime'] is String &&
            next['beforeId'] is String;
        return Column(
          children: [
            if (more || cursors.length > 1)
              Wrap(
                alignment: WrapAlignment.center,
                crossAxisAlignment: WrapCrossAlignment.center,
                spacing: 10,
                children: [
                  if (cursors.length > 1)
                    TextButton(
                      onPressed: () => change(null),
                      child: const Text('Mới hơn'),
                    ),
                  Text('Trang ${cursors.length}'),
                  if (more)
                    TextButton(
                      onPressed: () => change({
                        'beforeTime': next['beforeTime'],
                        'beforeId': next['beforeId'],
                      }),
                      child: const Text('Cũ hơn'),
                    ),
                ],
              ),
            Expanded(
              child: items.isEmpty
                  ? Center(child: Text(widget.empty))
                  : ListView.builder(
                      key: ObjectKey(current),
                      itemCount: items.length,
                      itemBuilder: (_, index) => widget.tile(items[index]),
                    ),
            ),
          ],
        );
      },
    );
  }
}
