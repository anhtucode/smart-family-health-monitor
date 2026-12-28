import 'package:material_ui/material_ui.dart';

import 'api.dart';
import 'session.dart';
import 'widgets.dart';
import 'event_list.dart';
import 'profile.dart';
import 'chat.dart';
import 'push.dart';

class HomeScreen extends StatefulWidget {
  final AppSession session;
  final PushCoordinator? push;
  const HomeScreen({super.key, required this.session, this.push});
  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  int index = 0;
  String? _opened;
  int _openRevision = 0;
  int _notificationRevision = 0, _viewedRevision = 0;
  @override
  void initState() {
    super.initState();
    _opened = widget.push?.openedNotificationId;
    _openRevision = widget.push?.openRevision ?? 0;
    _notificationRevision = widget.push?.notificationRevision ?? 0;
    if (_opened != null) index = 2;
    widget.push?.addListener(_pushChanged);
  }

  void _pushChanged() {
    final opened = widget.push?.openedNotificationId;
    final revision = widget.push?.openRevision ?? 0;
    final notificationRevision = widget.push?.notificationRevision ?? 0;
    if (mounted &&
        (revision != _openRevision ||
            notificationRevision != _notificationRevision)) {
      setState(() {
        _notificationRevision = notificationRevision;
        if (opened != null && revision != _openRevision) index = 2;
        _opened = opened;
        _openRevision = revision;
        if (index == 2) _viewedRevision = notificationRevision;
      });
    }
  }

  void _select(int value) => setState(() {
    index = value;
    if (index == 2) _viewedRevision = _notificationRevision;
  });

  @override
  void dispose() {
    widget.push?.removeListener(_pushChanged);
    super.dispose();
  }

  static const labels = [
    'Hồ sơ sức khỏe',
    'Gia đình',
    'Thông báo',
    'Trợ lý AI',
    'Tài khoản',
  ];
  static const icons = [
    Icons.favorite_outline,
    Icons.groups_outlined,
    Icons.notifications_outlined,
    Icons.chat_bubble_outline,
    Icons.person_outline,
  ];
  @override
  Widget build(BuildContext context) {
    final page = switch (index) {
      0 => ProfilesPage(session: widget.session),
      1 => FamiliesPage(session: widget.session),
      2 => NotificationsPage(session: widget.session, push: widget.push),
      3 => AssistantPage(session: widget.session),
      _ => AccountPage(session: widget.session),
    };
    final wide = MediaQuery.sizeOf(context).width >= 900;
    return Scaffold(
      appBar: AppBar(
        title: Text(labels[index]),
        actions: [
          IconButton(
            tooltip: 'Mở thông báo',
            onPressed: () => _select(2),
            icon: Badge(
              isLabelVisible:
                  index != 2 && _notificationRevision > _viewedRevision,
              child: const Icon(Icons.notifications_outlined),
            ),
          ),
          const Padding(
            padding: EdgeInsets.all(16),
            child: Icon(Icons.monitor_heart_outlined),
          ),
        ],
      ),
      body: Column(
        children: [
          if (widget.session.accessNotice != null)
            MaterialBanner(
              content: Text(widget.session.accessNotice!),
              actions: [
                TextButton(
                  onPressed: widget.session.dismissNotice,
                  child: const Text('Đóng'),
                ),
              ],
            ),
          Expanded(
            child: Row(
              children: [
                if (wide)
                  NavigationRail(
                    selectedIndex: index,
                    onDestinationSelected: _select,
                    labelType: NavigationRailLabelType.all,
                    destinations: [
                      for (int i = 0; i < labels.length; i++)
                        NavigationRailDestination(
                          icon: Icon(icons[i]),
                          label: Text(labels[i]),
                        ),
                    ],
                  ),
                Expanded(child: page),
              ],
            ),
          ),
        ],
      ),
      bottomNavigationBar: wide
          ? null
          : NavigationBar(
              selectedIndex: index,
              onDestinationSelected: _select,
              destinations: [
                for (int i = 0; i < labels.length; i++)
                  NavigationDestination(
                    icon: Icon(icons[i]),
                    label: i == 0 ? 'Hồ sơ' : labels[i],
                  ),
              ],
            ),
    );
  }
}

class ProfilesPage extends StatefulWidget {
  final AppSession session;
  const ProfilesPage({super.key, required this.session});
  @override
  State<ProfilesPage> createState() => _ProfilesPageState();
}

class _ProfilesPageState extends State<ProfilesPage> {
  late Future<dynamic> data;
  @override
  void initState() {
    super.initState();
    reload();
  }

  void reload() => setState(() {
    data = widget.session.call('GET', '/api/profiles');
  });
  Future<void> create() async {
    final name = await askText(
      context,
      'Tạo hồ sơ sức khỏe',
      'Họ và tên người được theo dõi',
    );
    if (name == null) return;
    try {
      await widget.session.call(
        'POST',
        '/api/profiles',
        body: {'fullName': name},
      );
      if (mounted) reload();
    } catch (e) {
      if (mounted) showError(context, e);
    }
  }

  @override
  Widget build(BuildContext context) => Column(
    children: [
      Padding(
        padding: const EdgeInsets.all(16),
        child: Row(
          children: [
            const Expanded(child: Text('Chọn người bạn muốn theo dõi')),
            IconButton(
              onPressed: reload,
              tooltip: 'Làm mới',
              icon: const Icon(Icons.refresh),
            ),
            FilledButton.icon(
              onPressed: create,
              icon: const Icon(Icons.add),
              label: const Text('Tạo hồ sơ'),
            ),
          ],
        ),
      ),
      Expanded(
        child: DataView(
          future: data,
          retry: reload,
          builder: (value) {
            final profiles = objects(value);
            if (profiles.isEmpty)
              return const Center(
                child: Text(
                  'Chưa có hồ sơ. Tạo hồ sơ hoặc nhờ người quản lý cấp quyền.',
                ),
              );
            return ListView.builder(
              padding: const EdgeInsets.symmetric(horizontal: 16),
              itemCount: profiles.length,
              itemBuilder: (context, index) {
                final profile = profiles[index];
                return Card(
                  child: ListTile(
                    leading: const CircleAvatar(
                      child: Icon(Icons.person_outline),
                    ),
                    title: Text('${profile['full_name']}'),
                    subtitle: const Text(
                      'Xem giám sát, lịch sử và quyền truy cập',
                    ),
                    trailing: const Icon(Icons.chevron_right),
                    onTap: () async {
                      await Navigator.push(
                        context,
                        MaterialPageRoute<void>(
                          builder: (_) => ProfileScreen(
                            session: widget.session,
                            profile: profile,
                          ),
                        ),
                      );
                      if (mounted) reload();
                    },
                  ),
                );
              },
            );
          },
        ),
      ),
    ],
  );
}

String familyRole(Object? role) => switch (role) {
  'OWNER' => 'Chủ gia đình',
  'MANAGER' => 'Quản lý',
  'MEMBER' => 'Thành viên',
  _ => 'Chưa rõ vai trò',
};

class FamiliesPage extends StatefulWidget {
  final AppSession session;
  const FamiliesPage({super.key, required this.session});
  @override
  State<FamiliesPage> createState() => _FamiliesPageState();
}

class _FamiliesPageState extends State<FamiliesPage> {
  late Future<dynamic> data;
  @override
  void initState() {
    super.initState();
    reload();
  }

  void reload() => setState(() {
    data = widget.session.call('GET', '/api/families');
  });
  Future<void> action(bool accept) async {
    final value = await askText(
      context,
      accept ? 'Tham gia gia đình' : 'Tạo gia đình',
      accept ? 'Mã lời mời' : 'Tên gia đình',
    );
    if (value == null) return;
    try {
      await widget.session.call(
        'POST',
        accept ? '/api/families/invitations/accept' : '/api/families',
        body: accept ? {'token': value} : {'name': value},
      );
      if (mounted) reload();
    } catch (e) {
      if (mounted) showError(context, e);
    }
  }

  @override
  Widget build(BuildContext context) => Column(
    children: [
      Padding(
        padding: const EdgeInsets.all(16),
        child: Wrap(
          spacing: 12,
          children: [
            FilledButton.icon(
              onPressed: () => action(false),
              icon: const Icon(Icons.add),
              label: const Text('Tạo gia đình'),
            ),
            OutlinedButton(
              onPressed: () => action(true),
              child: const Text('Nhập mã lời mời'),
            ),
            IconButton(onPressed: reload, icon: const Icon(Icons.refresh)),
          ],
        ),
      ),
      Expanded(
        child: DataView(
          future: data,
          retry: reload,
          builder: (value) {
            final families = objects(value);
            if (families.isEmpty)
              return const Center(
                child: Text('Bạn chưa tham gia gia đình nào.'),
              );
            return ListView(
              children: [
                for (final family in families)
                  Card(
                    child: ListTile(
                      leading: const Icon(Icons.groups_outlined),
                      title: Text('${family['name']}'),
                      subtitle: Text(familyRole(family['role'])),
                      trailing: const Icon(Icons.chevron_right),
                      onTap: () async {
                        await Navigator.push(
                          context,
                          MaterialPageRoute<void>(
                            builder: (_) => FamilyDetail(
                              session: widget.session,
                              family: family,
                            ),
                          ),
                        );
                        if (mounted) reload();
                      },
                    ),
                  ),
              ],
            );
          },
        ),
      ),
    ],
  );
}

class FamilyDetail extends StatefulWidget {
  final AppSession session;
  final Json family;
  const FamilyDetail({super.key, required this.session, required this.family});
  @override
  State<FamilyDetail> createState() => _FamilyDetailState();
}

class _FamilyDetailState extends State<FamilyDetail> {
  late Future<dynamic> data;
  String? currentName;
  String get path => '/api/families/${widget.family['family_id']}';
  @override
  void initState() {
    super.initState();
    reload();
  }

  void reload() => setState(() {
    data = Future.wait([
      widget.session.call('GET', path),
      widget.session.call('GET', '$path/members'),
      widget.session.call('GET', '$path/profiles'),
    ]);
  });
  Future<void> invite() async {
    final email = await askText(context, 'Mời người thân', 'Email người nhận');
    if (email == null) return;
    try {
      final result = object(
        await widget.session.call(
          'POST',
          '$path/invitations',
          body: {'email': email},
        ),
      );
      if (!mounted) return;
      await showDialog<void>(
        context: context,
        builder: (ctx) => AlertDialog(
          title: const Text('Mã lời mời'),
          content: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text('Dành cho ${result['invited_email']}'),
                const SizedBox(height: 12),
                SelectableText(
                  '${result['invitation_token']}',
                  key: const ValueKey('invitation-code'),
                ),
                const SizedBox(height: 12),
                Text(
                  'Mã dùng một lần, hết hạn lúc ${displayTime(result['expires_at'])}.',
                ),
              ],
            ),
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(ctx),
              child: const Text('Đóng'),
            ),
          ],
        ),
      );
    } catch (e) {
      if (mounted) showError(context, e);
    }
  }

  Future<void> role(Json member, String next) async {
    try {
      await widget.session.call(
        'PUT',
        '$path/members/${member['user_id']}/role',
        body: {'role': next},
      );
      if (mounted) reload();
    } catch (e) {
      if (mounted) showError(context, e);
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(
      title: Text(currentName ?? '${widget.family['name']}'),
      actions: [IconButton(onPressed: reload, icon: const Icon(Icons.refresh))],
    ),
    body: DataView(
      future: data,
      retry: reload,
      builder: (value) {
        final list = value as List;
        final info = object(list[0]);
        final members = objects(list[1]);
        final profiles = objects(list[2]);
        final own = members
            .where((m) => m['user_id'] == widget.session.user?['user_id'])
            .firstOrNull;
        final manager = {'OWNER', 'MANAGER'}.contains(own?['role']);
        final lastOwner =
            own?['role'] == 'OWNER' &&
            members.where((m) => m['role'] == 'OWNER').length == 1;
        return ListView(
          padding: const EdgeInsets.all(20),
          children: [
            Text(
              '${info['name']}',
              style: Theme.of(context).textTheme.headlineSmall,
            ),
            const SizedBox(height: 12),
            Wrap(
              spacing: 12,
              children: [
                if (manager)
                  OutlinedButton.icon(
                    onPressed: invite,
                    icon: const Icon(Icons.person_add_outlined),
                    label: const Text('Mời thành viên'),
                  ),
                if (manager)
                  OutlinedButton(
                    onPressed: () async {
                      final name = await askText(
                        context,
                        'Đổi tên gia đình',
                        'Tên gia đình',
                        initial: '${info['name']}',
                      );
                      if (name == null) return;
                      try {
                        await widget.session.call(
                          'PATCH',
                          path,
                          body: {'name': name},
                        );
                        if (mounted) {
                          setState(() {
                            currentName = name;
                          });
                          reload();
                        }
                      } catch (e) {
                        if (context.mounted) showError(context, e);
                      }
                    },
                    child: const Text('Đổi tên gia đình'),
                  ),
                OutlinedButton(
                  onPressed: lastOwner
                      ? null
                      : () async {
                          if (!await confirmAction(
                                context,
                                'Rời gia đình?',
                                'Bạn sẽ rời nhóm. Các quyền đã cấp riêng trên hồ sơ vẫn có hiệu lực.',
                                'Rời nhóm',
                              ) ||
                              !mounted)
                            return;
                          try {
                            await widget.session.call('POST', '$path/leave');
                            if (context.mounted) Navigator.pop(context);
                          } catch (e) {
                            if (context.mounted) showError(context, e);
                          }
                        },
                  child: const Text('Rời gia đình'),
                ),
              ],
            ),
            if (lastOwner)
              const Text(
                'Hãy chỉ định thêm một chủ gia đình trước khi rời nhóm.',
              ),
            const SizedBox(height: 20),
            Text(
              'Thành viên trong gia đình',
              style: Theme.of(context).textTheme.titleLarge,
            ),
            for (final member in members)
              ListTile(
                title: Text('${member['display_name']}'),
                subtitle: Text('${member['email']}'),
                trailing:
                    manager &&
                        !(lastOwner && member['role'] == 'OWNER') &&
                        (own?['role'] == 'OWNER' || member['role'] != 'OWNER')
                    ? PopupMenuButton<String>(
                        initialValue: '${member['role']}',
                        onSelected: (next) => role(member, next),
                        itemBuilder: (_) => [
                          for (final r in [
                            'MEMBER',
                            'MANAGER',
                            if (own?['role'] == 'OWNER') 'OWNER',
                          ])
                            PopupMenuItem(value: r, child: Text(familyRole(r))),
                        ],
                        child: Padding(
                          padding: const EdgeInsets.all(8),
                          child: Text(familyRole(member['role'])),
                        ),
                      )
                    : Text(familyRole(member['role'])),
              ),
            const SizedBox(height: 20),
            Text(
              'Hồ sơ bạn được phép xem',
              style: Theme.of(context).textTheme.titleLarge,
            ),
            if (profiles.isEmpty)
              const Padding(
                padding: EdgeInsets.all(12),
                child: Text('Gia đình chưa có hồ sơ bạn được cấp quyền.'),
              ),
            for (final p in profiles)
              ListTile(
                title: Text('${p['full_name']}'),
                trailing: const Icon(Icons.chevron_right),
                onTap: () => Navigator.push(
                  context,
                  MaterialPageRoute<void>(
                    builder: (_) =>
                        ProfileScreen(session: widget.session, profile: p),
                  ),
                ),
              ),
          ],
        );
      },
    ),
  );
}

class NotificationsPage extends StatefulWidget {
  final AppSession session;
  final PushCoordinator? push;
  const NotificationsPage({super.key, required this.session, this.push});
  @override
  State<NotificationsPage> createState() => _NotificationsPageState();
}

class _NotificationsPageState extends State<NotificationsPage> {
  int revision = 0, reset = 0;
  bool unread = false;
  int _pushRevision = 0;
  @override
  void initState() {
    super.initState();
    _pushRevision = widget.push?.notificationRevision ?? 0;
    widget.push?.addListener(_pushChanged);
  }

  void _pushChanged() {
    if (!mounted) return;
    final revision = widget.push?.notificationRevision ?? 0;
    if (revision != _pushRevision) {
      _pushRevision = revision;
      reload();
    } else {
      setState(() {});
    }
  }

  @override
  void dispose() {
    widget.push?.removeListener(_pushChanged);
    super.dispose();
  }

  void reload() => setState(() => reset++);
  Future<void> mark(Json notification, bool ack) async {
    try {
      await widget.session.call(
        'POST',
        '/api/notifications/${notification['notification_id']}/${ack ? 'acknowledge' : 'read'}',
      );
      if (mounted) setState(() => revision++);
    } catch (e) {
      if (mounted) {
        if (e is ApiError && (e.status == 403 || e.status == 404)) reload();
        showError(context, e);
      }
    }
  }

  @override
  Widget build(BuildContext context) => Column(
    children: [
      if (widget.push case final push?) ...[
        SwitchListTile(
          title: const Text('Nhận thông báo trên thiết bị này'),
          subtitle: Text(
            push.unavailableReason ??
                (push.busy
                    ? 'Đang cập nhật...'
                    : push.enabled
                    ? 'Đã bật'
                    : 'Đang tắt'),
          ),
          value: push.enabled,
          onChanged: push.busy || !push.ready || push.unavailableReason != null
              ? null
              : (value) async {
                  if (value) {
                    await push.enable();
                  } else {
                    await push.disable();
                  }
                },
        ),
        if (push.error case final message?)
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 16),
            child: Text(message),
          ),
        if (!push.ready && !push.busy && push.unavailableReason == null)
          TextButton(
            onPressed: push.initialize,
            child: const Text('Kết nối lại dịch vụ thông báo'),
          ),
      ],
      SwitchListTile(
        title: const Text('Chỉ chưa đọc'),
        value: unread,
        secondary: IconButton(
          onPressed: reload,
          icon: const Icon(Icons.refresh),
        ),
        onChanged: (v) {
          unread = v;
          reload();
        },
      ),
      Expanded(
        child: EventList(
          key: ValueKey(reset),
          session: widget.session,
          path: '/api/notifications',
          filters: {'unreadOnly': '$unread'},
          revision: revision,
          empty: 'Không có thông báo trong danh sách này.',
          tile: (n) {
            final read = n['read_at'] != null;
            final ack = n['acknowledged_at'] != null;
            return Card(
              child: ListTile(
                leading: Icon(
                  read
                      ? Icons.notifications_none
                      : Icons.notifications_active_outlined,
                ),
                title: Text(alertLabel('${n['event_type']}')),
                subtitle: Text(
                  '${displayTime(n['created_at'])}\n${n['lifecycle_state'] == 'ACTIVE' ? 'Đang mở' : 'Đã kết thúc'} • ${ack
                      ? 'Đã xác nhận'
                      : read
                      ? 'Đã đọc'
                      : 'Chưa đọc'}',
                ),
                isThreeLine: true,
                trailing: ack
                    ? const Icon(Icons.done_all, semanticLabel: 'Đã xác nhận')
                    : PopupMenuButton<String>(
                        tooltip: 'Thao tác thông báo',
                        onSelected: (choice) => mark(n, choice == 'ack'),
                        itemBuilder: (_) => [
                          if (!read)
                            const PopupMenuItem(
                              value: 'read',
                              child: Text('Đánh dấu đã đọc'),
                            ),
                          const PopupMenuItem(
                            value: 'ack',
                            child: Text('Xác nhận đã xem'),
                          ),
                        ],
                      ),
                onTap: read ? null : () => mark(n, false),
              ),
            );
          },
        ),
      ),
    ],
  );
}

class AccountPage extends StatelessWidget {
  final AppSession session;
  const AccountPage({super.key, required this.session});
  @override
  Widget build(BuildContext context) => ListView(
    padding: const EdgeInsets.all(24),
    children: [
      const CircleAvatar(
        radius: 36,
        child: Icon(Icons.person_outline, size: 40),
      ),
      const SizedBox(height: 20),
      Text(
        '${session.user?['display_name']}',
        textAlign: TextAlign.center,
        style: Theme.of(context).textTheme.headlineSmall,
      ),
      Text('${session.user?['email']}', textAlign: TextAlign.center),
      const SizedBox(height: 24),
      OutlinedButton(
        onPressed: () async {
          final name = await askText(
            context,
            'Cập nhật tài khoản',
            'Họ và tên',
            initial: '${session.user?['display_name']}',
          );
          if (name == null) return;
          try {
            await session.updateName(name);
          } catch (e) {
            if (context.mounted) showError(context, e);
          }
        },
        child: const Text('Đổi tên hiển thị'),
      ),
      const SizedBox(height: 12),
      FilledButton(
        onPressed: () async {
          try {
            await session.logout();
          } catch (_) {
            /* Local session is always removed. */
          }
        },
        child: const Text('Đăng xuất'),
      ),
    ],
  );
}
