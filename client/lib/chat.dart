import 'dart:async';

import 'package:material_ui/material_ui.dart';

import 'api.dart';
import 'session.dart';
import 'widgets.dart';
import 'knowledge.dart';

Map<String, String> pageQuery(Json? cursor) => {
  'limit': '50',
  if (cursor != null) 'beforeTime': '${cursor['beforeTime']}',
  if (cursor != null) 'beforeId': '${cursor['beforeId']}',
};

class AssistantPage extends StatefulWidget {
  final AppSession session;
  const AssistantPage({super.key, required this.session});
  @override
  State<AssistantPage> createState() => _AssistantPageState();
}

class _AssistantPageState extends State<AssistantPage> {
  late Future<dynamic> data;
  final cursors = <Json?>[null];
  @override
  void initState() {
    super.initState();
    reload();
  }

  void reload() => setState(() {
    data = widget.session.call(
      'GET',
      '/api/ai/conversations',
      query: pageQuery(cursors.last),
    );
  });
  Future<void> refresh() async {
    try {
      await widget.session.refreshUser();
      if (mounted) reload();
    } catch (e) {
      if (mounted) showError(context, e);
    }
  }

  Future<void> open(Json conversation) async {
    await Navigator.push(
      context,
      MaterialPageRoute<void>(
        builder: (_) => ConversationScreen(
          session: widget.session,
          conversation: conversation,
        ),
      ),
    );
    if (mounted) reload();
  }

  Future<void> create() async {
    try {
      final result = object(
        await widget.session.call('POST', '/api/ai/conversations'),
      );
      cursors
        ..clear()
        ..add(null);
      if (mounted) await open(result);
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
          runSpacing: 8,
          crossAxisAlignment: WrapCrossAlignment.center,
          children: [
            FilledButton.icon(
              onPressed: create,
              icon: const Icon(Icons.add_comment_outlined),
              label: const Text('Hội thoại mới'),
            ),
            IconButton(
              onPressed: refresh,
              tooltip: 'Làm mới hội thoại',
              icon: const Icon(Icons.refresh),
            ),
            if (widget.session.user?['knowledge_admin'] == true)
              OutlinedButton.icon(
                onPressed: () => Navigator.push(
                  context,
                  MaterialPageRoute<void>(
                    builder: (_) => KnowledgePage(session: widget.session),
                  ),
                ),
                icon: const Icon(Icons.library_books_outlined),
                label: const Text('Tài liệu kiến thức'),
              ),
          ],
        ),
      ),
      const Padding(
        padding: EdgeInsets.symmetric(horizontal: 16),
        child: Text(
          'Hỏi số liệu của hồ sơ được cấp quyền hoặc kiến thức có nguồn. Trợ lý không chẩn đoán hay kê đơn.',
        ),
      ),
      const SizedBox(height: 12),
      Expanded(
        child: DataView(
          future: data,
          retry: reload,
          builder: (value) {
            final result = object(value);
            final items = objects(result['items']);
            return Column(
              children: [
                Expanded(
                  child: items.isEmpty
                      ? const Center(
                          child: Text(
                            'Chưa có hội thoại. Bắt đầu bằng một câu hỏi.',
                          ),
                        )
                      : ListView.builder(
                          padding: const EdgeInsets.symmetric(horizontal: 16),
                          itemCount: items.length,
                          itemBuilder: (context, index) {
                            final item = items[index];
                            return Card(
                              child: ListTile(
                                leading: Icon(
                                  item['archived'] == true
                                      ? Icons.archive_outlined
                                      : Icons.chat_bubble_outline,
                                ),
                                title: Text('${item['title']}'),
                                subtitle: Text(
                                  '${displayTime(item['created_at'])}${item['archived'] == true ? ' • Đã lưu trữ' : ''}',
                                ),
                                trailing: const Icon(Icons.chevron_right),
                                onTap: () => open(item),
                              ),
                            );
                          },
                        ),
                ),
                Row(
                  mainAxisAlignment: MainAxisAlignment.center,
                  children: [
                    TextButton(
                      onPressed: cursors.length > 1
                          ? () {
                              cursors.removeLast();
                              reload();
                            }
                          : null,
                      child: const Text('Trang trước'),
                    ),
                    TextButton(
                      onPressed: result['has_more'] == true
                          ? () {
                              cursors.add(object(result['next_cursor']));
                              reload();
                            }
                          : null,
                      child: const Text('Hội thoại cũ hơn'),
                    ),
                  ],
                ),
              ],
            );
          },
        ),
      ),
    ],
  );
}

class ConversationScreen extends StatefulWidget {
  final AppSession session;
  final Json conversation;
  const ConversationScreen({
    super.key,
    required this.session,
    required this.conversation,
  });
  @override
  State<ConversationScreen> createState() => _ConversationScreenState();
}

class _ConversationScreenState extends State<ConversationScreen>
    with WidgetsBindingObserver {
  final question = TextEditingController();
  final scroll = ScrollController();
  final selected = <String>{};
  final cursors = <Json?>[null];
  List<Json> profiles = [], messages = [];
  Json? nextCursor;
  Object? error, profileError;
  Timer? poll, freshness;
  bool loading = true, sending = false, refreshing = false, archived = false;
  int fetchVersion = 0;
  int profileVersion = 0;
  bool profilesRefreshing = false;
  bool foreground = true;
  bool get checkingSelection => selected.isNotEmpty && profiles.isEmpty;
  String get id => '${widget.conversation['conversation_id']}';
  @override
  void initState() {
    super.initState();
    archived = widget.conversation['archived'] == true;
    WidgetsBinding.instance.addObserver(this);
    unawaited(loadProfiles());
    unawaited(load());
    startPoll();
  }

  void startPoll() {
    poll?.cancel();
    poll = Timer.periodic(const Duration(seconds: 5), (_) {
      if (!refreshing) unawaited(load());
      if (!profilesRefreshing) unawaited(loadProfiles());
    });
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    foreground = state == AppLifecycleState.resumed;
    if (foreground) {
      unawaited(load());
      unawaited(loadProfiles());
      startPoll();
    } else {
      poll?.cancel();
      freshness?.cancel();
      fetchVersion++;
      profileVersion++;
      profilesRefreshing = false;
      if (mounted)
        setState(() {
          messages = [];
          profiles = [];
          nextCursor = null;
          profileError = null;
          loading = true;
        });
    }
  }

  Future<void> loadProfiles() async {
    if (!foreground || profilesRefreshing) return;
    profilesRefreshing = true;
    final current = ++profileVersion;
    try {
      final visible = objects(
        await widget.session.call('GET', '/api/profiles'),
      );
      final allowed = <Json>[];
      for (final p in visible) {
        if (!mounted || current != profileVersion) return;
        final access = object(
          await widget.session.call(
            'GET',
            '/api/profiles/${p['profile_id']}/permissions',
          ),
        );
        if (access['VIEW_HEALTH'] == true) allowed.add(p);
      }
      if (mounted && current == profileVersion)
        setState(() {
          profiles = allowed;
          profileError = null;
          selected.removeWhere(
            (id) => !profiles.any((p) => p['profile_id'] == id),
          );
        });
    } catch (e) {
      if (mounted && current == profileVersion)
        setState(() {
          profiles = [];
          selected.clear();
          profileError = e;
        });
    } finally {
      if (current == profileVersion) profilesRefreshing = false;
    }
  }

  Future<void> load() async {
    if (!foreground) return;
    final version = ++fetchVersion;
    refreshing = true;
    try {
      final result = object(
        await widget.session.call(
          'GET',
          '/api/ai/conversations/$id/messages',
          query: pageQuery(cursors.last),
        ),
      );
      if (!mounted || version != fetchVersion) return;
      setState(() {
        messages = objects(result['items']);
        nextCursor = result['has_more'] == true
            ? object(result['next_cursor'])
            : null;
        loading = false;
        error = null;
      });
      freshness?.cancel();
      freshness = Timer(const Duration(seconds: 12), () {
        if (mounted)
          setState(() {
            messages = [];
            error = const ApiError(
              0,
              'STALE_CHAT',
              'Chưa kiểm tra được quyền và nguồn mới nhất. Nội dung đã được ẩn.',
            );
          });
      });
    } catch (e) {
      if (mounted && version == fetchVersion)
        setState(() {
          messages = [];
          loading = false;
          error = e;
        });
    } finally {
      if (version == fetchVersion) refreshing = false;
    }
  }

  Future<void> send() async {
    final text = question.text.trim();
    if (!foreground || checkingSelection || text.isEmpty || sending || archived)
      return;
    FocusScope.of(context).unfocus();
    setState(() => sending = true);
    try {
      await widget.session.call(
        'POST',
        '/api/ai/conversations/$id/messages',
        body: {'question': text, 'profileIds': selected.toList()},
      );
      if (!mounted) return;
      question.clear();
      cursors
        ..clear()
        ..add(null);
      await load();
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted && scroll.hasClients)
          scroll.jumpTo(scroll.position.maxScrollExtent);
      });
    } on ApiError catch (e) {
      if (e.status == 403 && mounted)
        widget.session.healthPermissionRevoked(e.message);
      if (mounted && foreground) {
        showError(context, e);
        await load();
      }
    } catch (e) {
      if (mounted && foreground) showError(context, e);
    } finally {
      if (mounted) setState(() => sending = false);
    }
  }

  Future<void> archive() async {
    try {
      await widget.session.call(
        'PATCH',
        '/api/ai/conversations/$id',
        body: {'archived': !archived},
      );
      if (mounted) setState(() => archived = !archived);
    } catch (e) {
      if (mounted) showError(context, e);
    }
  }

  Future<void> remove() async {
    final yes = await confirmAction(
      context,
      'Xóa hội thoại?',
      'Các tin nhắn trong hội thoại này sẽ bị xóa.',
      'Xóa',
    );
    if (!yes || !mounted) return;
    try {
      await widget.session.call('DELETE', '/api/ai/conversations/$id');
      if (mounted) Navigator.pop(context);
    } catch (e) {
      if (mounted) showError(context, e);
    }
  }

  @override
  void dispose() {
    poll?.cancel();
    freshness?.cancel();
    WidgetsBinding.instance.removeObserver(this);
    question.dispose();
    scroll.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(
      title: Text(archived ? 'Hội thoại đã lưu trữ' : 'Trợ lý AI'),
      actions: [
        IconButton(
          onPressed: load,
          tooltip: 'Làm mới tin nhắn',
          icon: const Icon(Icons.refresh),
        ),
        IconButton(
          onPressed: sending ? null : archive,
          tooltip: archived ? 'Mở lại hội thoại' : 'Lưu trữ hội thoại',
          icon: Icon(
            archived ? Icons.unarchive_outlined : Icons.archive_outlined,
          ),
        ),
        IconButton(
          onPressed: sending ? null : remove,
          tooltip: 'Xóa hội thoại',
          icon: const Icon(Icons.delete_outline),
        ),
      ],
    ),
    body: !foreground
        ? const SizedBox.shrink()
        : Column(
            children: [
              ExpansionTile(
                onExpansionChanged: (open) {
                  if (open) FocusScope.of(context).unfocus();
                },
                title: Text(
                  checkingSelection
                      ? 'Đang kiểm tra quyền xem hồ sơ…'
                      : selected.isEmpty
                      ? 'Chưa chọn hồ sơ • Có thể hỏi kiến thức chung'
                      : selected.length == 1
                      ? 'Đang hỏi về ${profiles.firstWhere((p) => p['profile_id'] == selected.first)['full_name']}'
                      : 'Đã chọn ${selected.length} hồ sơ',
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                ),
                subtitle: const Text(
                  'Chọn rõ người cần hỏi số liệu; tối đa 4 hồ sơ.',
                ),
                children: [
                  if (profileError != null)
                    TextButton(
                      onPressed: loadProfiles,
                      child: Text(friendlyError(profileError)),
                    ),
                  if (profiles.isEmpty && profileError == null)
                    const Padding(
                      padding: EdgeInsets.all(12),
                      child: Text('Chưa có hồ sơ được phép xem sức khỏe.'),
                    ),
                  if (profiles.isNotEmpty)
                    ConstrainedBox(
                      constraints: BoxConstraints(
                        maxHeight: MediaQuery.sizeOf(context).height * .26,
                      ),
                      child: ListView(
                        shrinkWrap: true,
                        primary: false,
                        children: [
                          for (final profile in profiles)
                            CheckboxListTile(
                              title: Text('${profile['full_name']}'),
                              value: selected.contains(profile['profile_id']),
                              onChanged: sending
                                  ? null
                                  : (value) {
                                      final profileId =
                                          '${profile['profile_id']}';
                                      if (value == true &&
                                          selected.length >= 4) {
                                        showError(
                                          context,
                                          const ApiError(
                                            400,
                                            'PROFILE_LIMIT',
                                            'Chọn tối đa 4 hồ sơ.',
                                          ),
                                        );
                                        return;
                                      }
                                      setState(() {
                                        if (value == true)
                                          selected.add(profileId);
                                        else
                                          selected.remove(profileId);
                                      });
                                    },
                            ),
                        ],
                      ),
                    ),
                ],
              ),
              Expanded(
                child: loading
                    ? const Center(child: CircularProgressIndicator())
                    : error != null
                    ? ErrorPanel(error: error, retry: load)
                    : messages.isEmpty
                    ? const Center(
                        child: Text(
                          'Bắt đầu bằng câu hỏi về số liệu hoặc kiến thức sức khỏe.',
                        ),
                      )
                    : ListView.builder(
                        controller: scroll,
                        padding: const EdgeInsets.all(16),
                        itemCount: messages.length,
                        itemBuilder: (context, index) {
                          final message = messages[index];
                          final user = message['role'] == 'USER';
                          final status = '${message['status']}';
                          final hidden = {
                            'REDACTED',
                            'SOURCE_WITHDRAWN',
                          }.contains(status);
                          return Align(
                            alignment: user
                                ? Alignment.centerRight
                                : Alignment.centerLeft,
                            child: ConstrainedBox(
                              constraints: const BoxConstraints(maxWidth: 850),
                              child: Card(
                                color: user
                                    ? Theme.of(context)
                                          .colorScheme
                                          .primaryContainer
                                    : null,
                                child: Padding(
                                  padding: const EdgeInsets.all(16),
                                  child: Column(
                                    crossAxisAlignment:
                                        CrossAxisAlignment.start,
                                    children: [
                                      Text(
                                        user ? 'Bạn' : 'Trợ lý AI',
                                        style: const TextStyle(
                                          fontWeight: FontWeight.bold,
                                        ),
                                      ),
                                      const SizedBox(height: 8),
                                      SelectableText('${message['content']}'),
                                      if (status == 'PENDING')
                                        const Text('Đang xử lý…'),
                                      if (status == 'FAILED')
                                        const Text(
                                          'Chưa có câu trả lời. Kiểm tra lịch sử trước khi gửi lại.',
                                        ),
                                      if (status == 'KNOWLEDGE_UNAVAILABLE')
                                        const Text(
                                          'Chưa đủ nguồn kiến thức để giải thích.',
                                        ),
                                      if (!hidden)
                                        for (final source in objects(
                                          message['citations'],
                                        ))
                                          TextButton.icon(
                                            onPressed: () => Navigator.push(
                                              context,
                                              MaterialPageRoute<void>(
                                                builder: (_) => SourceScreen(
                                                  session: widget.session,
                                                  document:
                                                      '${source['document_id']}',
                                                  title: '${source['title']}',
                                                  initialPage:
                                                      source['source_page']
                                                          is int
                                                      ? source['source_page']
                                                            as int
                                                      : 1,
                                                ),
                                              ),
                                            ),
                                            icon: const Icon(
                                              Icons.menu_book_outlined,
                                            ),
                                            label: Text(
                                              '[${(source['citation_order'] as num? ?? 0) + 1}] ${source['title']} • ${source['publisher'] ?? ''} • ${source['version']}${source['source_page'] != null ? ' • Trang ${source['source_page']}' : ''}',
                                            ),
                                          ),
                                      const SizedBox(height: 4),
                                      Text(
                                        displayTime(message['created_at']),
                                        style: Theme.of(context)
                                            .textTheme
                                            .bodySmall,
                                      ),
                                    ],
                                  ),
                                ),
                              ),
                            ),
                          );
                        },
                      ),
              ),
              if (nextCursor != null || cursors.length > 1)
                Row(
                  mainAxisAlignment: MainAxisAlignment.center,
                  children: [
                    TextButton(
                      onPressed: nextCursor != null
                          ? () {
                              cursors.add(nextCursor);
                              unawaited(load());
                            }
                          : null,
                      child: const Text('Tin nhắn cũ hơn'),
                    ),
                    TextButton(
                      onPressed: cursors.length > 1
                          ? () {
                              cursors.removeLast();
                              unawaited(load());
                            }
                          : null,
                      child: const Text('Tin mới hơn'),
                    ),
                  ],
                ),
              SafeArea(
                top: false,
                child: Padding(
                  padding: const EdgeInsets.all(12),
                  child: Row(
                    crossAxisAlignment: CrossAxisAlignment.end,
                    children: [
                      Expanded(
                        child: TextField(
                          controller: question,
                          enabled: !sending && !archived,
                          minLines: 1,
                          maxLines: 4,
                          maxLength: 4000,
                          decoration: const InputDecoration(
                            labelText: 'Câu hỏi của bạn',
                            helperText: 'AI không thay thế tư vấn y tế.',
                          ),
                        ),
                      ),
                      const SizedBox(width: 8),
                      FilledButton(
                        onPressed: sending || archived || checkingSelection
                            ? null
                            : send,
                        child: sending
                            ? const SizedBox(
                                width: 22,
                                height: 22,
                                child: CircularProgressIndicator(
                                  strokeWidth: 2,
                                ),
                              )
                            : const Text('Gửi'),
                      ),
                    ],
                  ),
                ),
              ),
            ],
          ),
  );
}
