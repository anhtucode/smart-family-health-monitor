import 'dart:async';
import 'dart:typed_data';

import 'package:file_selector/file_selector.dart';
import 'package:material_ui/material_ui.dart';

import 'api.dart';
import 'session.dart';
import 'widgets.dart';

class PickedKnowledge {
  final String name, media;
  final Uint8List bytes;
  const PickedKnowledge(this.name, this.media, this.bytes);
}

Future<PickedKnowledge?> pickKnowledgeFile() async {
  final file = await openFile(
    acceptedTypeGroups: const [
      XTypeGroup(
        label: 'PDF hoặc TXT',
        extensions: ['pdf', 'txt'],
        mimeTypes: ['application/pdf', 'text/plain'],
      ),
    ],
  );
  if (file == null) return null;
  if (await file.length() > 10 * 1024 * 1024)
    throw const ApiError(400, 'DOCUMENT_LIMIT', 'Tài liệu tối đa 10 MiB.');
  final name = file.name.toLowerCase();
  if (!name.endsWith('.pdf') && !name.endsWith('.txt'))
    throw const ApiError(400, 'DOCUMENT_TYPE', 'Chọn tệp PDF hoặc TXT UTF-8.');
  return PickedKnowledge(
    file.name,
    name.endsWith('.pdf') ? 'application/pdf' : 'text/plain',
    await file.readAsBytes(),
  );
}

String documentState(Json item) {
  final approval =
      {
        'PENDING': 'Chờ duyệt',
        'APPROVED': 'Đã duyệt',
        'REJECTED': 'Đã từ chối',
        'REVOKED': 'Đã thu hồi',
      }[item['approval_state']] ??
      'Chưa xác định';
  final index =
      {
        'NOT_INDEXED': 'Chưa lập chỉ mục',
        'INDEXING': 'Đang lập chỉ mục',
        'INDEXED': 'Đã lập chỉ mục',
        'FAILED': 'Lập chỉ mục thất bại',
      }[item['index_state']] ??
      '';
  return '$approval • $index${item['effective'] == true ? ' • Đang công bố' : ''}';
}

String documentProblem(dynamic code) => switch (code) {
  'ACCESS_REVOKED' => 'Phiên hoặc quyền quản trị không còn hiệu lực. Có thể yêu cầu lập chỉ mục lại sau khi đăng nhập.',
  'INVALID_DOCUMENT_OR_STORAGE' => 'Không đọc được nội dung hoặc tệp nguồn. Kiểm tra định dạng và phiên bản tài liệu.',
  'INDEX_TIMEOUT' => 'Lập chỉ mục quá thời gian; có thể thử lại.',
  'DOCUMENT_REVOKED' => 'Phiên bản đã thu hồi; tải bản mới nếu cần thay đổi.',
  _ => 'Lập chỉ mục chưa hoàn tất. Kiểm tra dịch vụ AI và thử lại.',
};

class KnowledgePage extends StatefulWidget {
  final AppSession session;
  final Future<PickedKnowledge?> Function()? chooseFile;
  const KnowledgePage({super.key, required this.session, this.chooseFile});
  @override
  State<KnowledgePage> createState() => _KnowledgePageState();
}

class _KnowledgePageState extends State<KnowledgePage> {
  final cursors = <Json?>[null];
  Json result = {};
  Object? error;
  bool loading = true, acting = false, refreshing = false;
  Timer? poll;
  int version = 0;
  @override
  void initState() {
    super.initState();
    unawaited(load());
    poll = Timer.periodic(const Duration(seconds: 5), (_) {
      if (!refreshing && !acting) unawaited(load());
    });
  }

  Future<void> load() async {
    final current = ++version;
    refreshing = true;
    try {
      final response = object(
        await widget.session.call(
          'GET',
          '/api/knowledge/documents',
          query: {
            'limit': '50',
            if (cursors.last != null)
              'beforeTime': '${cursors.last!['beforeTime']}',
            if (cursors.last != null)
              'beforeId': '${cursors.last!['beforeId']}',
          },
        ),
      );
      if (mounted && current == version)
        setState(() {
          result = response;
          error = null;
          loading = false;
        });
    } catch (e) {
      if (e is ApiError && e.status == 403 && mounted)
        widget.session.knowledgePermissionRevoked(e.message);
      if (mounted && current == version)
        setState(() {
          result = {};
          error = e;
          loading = false;
        });
    } finally {
      if (current == version) refreshing = false;
    }
  }

  Future<void> upload() async {
    final saved = await showDialog<bool>(
      context: context,
      barrierDismissible: false,
      builder: (_) => UploadKnowledgeDialog(
        session: widget.session,
        chooseFile: widget.chooseFile ?? pickKnowledgeFile,
      ),
    );
    if (saved == true && mounted) {
      cursors
        ..clear()
        ..add(null);
      await load();
    }
  }

  Future<void> action(Json item, String action) async {
    if (acting) return;
    final (title, detail, label) = switch (action) {
      'APPROVED' => (
        'Duyệt tài liệu?',
        'Xác nhận bạn đã kiểm tra nội dung và nguồn của “${item['title']}”.',
        'Duyệt',
      ),
      'REJECTED' => (
        'Từ chối tài liệu?',
        'Phiên bản này sẽ không được dùng làm nguồn. Nội dung sửa đổi cần tải thành bản mới.',
        'Từ chối',
      ),
      'REVOKED' => (
        'Thu hồi tài liệu?',
        'Trợ lý sẽ ngừng dùng nguồn này và ẩn câu trả lời liên quan. Muốn dùng nội dung sửa đổi, hãy tải bản mới.',
        'Thu hồi',
      ),
      'PUBLISH' => (
        'Công bố tài liệu?',
        'Nguồn này sẽ được dùng làm kiến thức chung cho người dùng hệ thống.',
        'Công bố',
      ),
      'UNPUBLISH' => (
        'Ngừng công bố?',
        'Trợ lý sẽ ngừng dùng nguồn này cho đến khi được công bố lại.',
        'Ngừng công bố',
      ),
      _ => (
        'Lập chỉ mục tài liệu?',
        'Trích xuất nội dung và tạo embedding cho phiên bản đã duyệt. Công bố là bước riêng sau khi hoàn tất.',
        'Lập chỉ mục',
      ),
    };
    if (!await confirmAction(context, title, detail, label) || !mounted) return;
    setState(() => acting = true);
    try {
      final path = '/api/knowledge/documents/${item['document_id']}';
      if ({'APPROVED', 'REJECTED', 'REVOKED'}.contains(action))
        await widget.session.call(
          'POST',
          '$path/review',
          body: {'decision': action},
        );
      else if (action == 'INDEX')
        await widget.session.call('POST', '$path/index');
      else
        await widget.session.call(
          'PUT',
          '$path/publication',
          body: {'effective': action == 'PUBLISH'},
        );
      if (mounted) await load();
    } catch (e) {
      if (e is ApiError && e.status == 403 && mounted)
        widget.session.knowledgePermissionRevoked(e.message);
      if (mounted) showError(context, e);
    } finally {
      if (mounted) setState(() => acting = false);
    }
  }

  @override
  void dispose() {
    poll?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(
      title: const Text('Tài liệu kiến thức'),
      actions: [
        IconButton(
          onPressed: load,
          tooltip: 'Làm mới tài liệu',
          icon: const Icon(Icons.refresh),
        ),
      ],
    ),
    body: Column(
      children: [
        Padding(
          padding: const EdgeInsets.all(16),
          child: Row(
            children: [
              const Expanded(
                child: Text(
                  '1. Tải lên   2. Duyệt   3. Lập chỉ mục   4. Công bố',
                ),
              ),
              const SizedBox(width: 8),
              FilledButton.icon(
                onPressed: acting ? null : upload,
                icon: const Icon(Icons.upload_file),
                label: const Text('Tải tài liệu'),
              ),
            ],
          ),
        ),
        if (acting) const LinearProgressIndicator(),
        Expanded(
          child: loading
              ? const Center(child: CircularProgressIndicator())
              : error != null
              ? ErrorPanel(error: error, retry: load)
              : objects(result['items']).isEmpty
              ? const Center(
                  child: Text(
                    'Chưa có tài liệu. Chọn PDF hoặc TXT UTF-8 để bắt đầu.',
                  ),
                )
              : ListView(
                  children: [
                    for (final item in objects(result['items']))
                      Card(
                        margin: const EdgeInsets.symmetric(
                          horizontal: 16,
                          vertical: 6,
                        ),
                        child: Padding(
                          padding: const EdgeInsets.all(16),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(
                                '${item['title']}',
                                style: Theme.of(context).textTheme.titleMedium,
                              ),
                              Text(
                                '${item['publisher']} • Phiên bản ${item['version']}',
                              ),
                              const SizedBox(height: 6),
                              Text(documentState(item)),
                              if (item['last_error_code'] != null)
                                Padding(
                                  padding: const EdgeInsets.only(top: 8),
                                  child: Text(
                                    documentProblem(item['last_error_code']),
                                  ),
                                ),
                              const SizedBox(height: 8),
                              Wrap(
                                spacing: 8,
                                runSpacing: 4,
                                children: [
                                  OutlinedButton.icon(
                                    onPressed: () => Navigator.push(
                                      context,
                                      MaterialPageRoute<void>(
                                        builder: (_) => SourceScreen(
                                          session: widget.session,
                                          document: '${item['document_id']}',
                                          title: '${item['title']}',
                                        ),
                                      ),
                                    ),
                                    icon: const Icon(Icons.menu_book_outlined),
                                    label: const Text('Xem tài liệu'),
                                  ),
                                  if (item['approval_state'] == 'PENDING') ...[
                                    FilledButton(
                                      onPressed: acting
                                          ? null
                                          : () => action(item, 'APPROVED'),
                                      child: const Text('Duyệt'),
                                    ),
                                    TextButton(
                                      onPressed: acting
                                          ? null
                                          : () => action(item, 'REJECTED'),
                                      child: const Text('Từ chối'),
                                    ),
                                  ],
                                  if (item['approval_state'] == 'APPROVED') ...[
                                    if ({
                                      'NOT_INDEXED',
                                      'FAILED',
                                    }.contains(item['index_state']))
                                      FilledButton(
                                        onPressed: acting
                                            ? null
                                            : () => action(item, 'INDEX'),
                                        child: Text(
                                          item['index_state'] == 'FAILED'
                                              ? 'Lập chỉ mục lại'
                                              : 'Lập chỉ mục',
                                        ),
                                      ),
                                    if (item['index_state'] == 'INDEXED')
                                      FilledButton(
                                        onPressed: acting
                                            ? null
                                            : () => action(
                                                item,
                                                item['effective'] == true
                                                    ? 'UNPUBLISH'
                                                    : 'PUBLISH',
                                              ),
                                        child: Text(
                                          item['effective'] == true
                                              ? 'Ngừng công bố'
                                              : 'Công bố',
                                        ),
                                      ),
                                    TextButton(
                                      onPressed: acting
                                          ? null
                                          : () => action(item, 'REVOKED'),
                                      child: const Text('Thu hồi'),
                                    ),
                                  ],
                                ],
                              ),
                            ],
                          ),
                        ),
                      ),
                  ],
                ),
        ),
        Row(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            TextButton(
              onPressed: cursors.length > 1
                  ? () {
                      cursors.removeLast();
                      unawaited(load());
                    }
                  : null,
              child: const Text('Trang trước'),
            ),
            TextButton(
              onPressed: result['has_more'] == true
                  ? () {
                      cursors.add(object(result['next_cursor']));
                      unawaited(load());
                    }
                  : null,
              child: const Text('Tài liệu cũ hơn'),
            ),
          ],
        ),
      ],
    ),
  );
}

class UploadKnowledgeDialog extends StatefulWidget {
  final AppSession session;
  final Future<PickedKnowledge?> Function() chooseFile;
  const UploadKnowledgeDialog({
    super.key,
    required this.session,
    required this.chooseFile,
  });
  @override
  State<UploadKnowledgeDialog> createState() => _UploadKnowledgeDialogState();
}

class _UploadKnowledgeDialogState extends State<UploadKnowledgeDialog> {
  final form = GlobalKey<FormState>();
  final title = TextEditingController(),
      publisher = TextEditingController(),
      version = TextEditingController(),
      url = TextEditingController();
  PickedKnowledge? file;
  Object? error;
  bool busy = false, picking = false;
  Future<void> pick() async {
    setState(() => picking = true);
    try {
      final selected = await widget.chooseFile();
      if (mounted && selected != null)
        setState(() {
          file = selected;
          error = null;
        });
    } catch (e) {
      if (mounted) setState(() => error = e);
    } finally {
      if (mounted) setState(() => picking = false);
    }
  }

  Future<void> save() async {
    if (!form.currentState!.validate() || file == null || busy) return;
    setState(() {
      busy = true;
      error = null;
    });
    try {
      await widget.session.uploadKnowledge(
        {
          'title': title.text.trim(),
          'publisher': publisher.text.trim(),
          'version': version.text.trim(),
          if (url.text.trim().isNotEmpty) 'sourceUrl': url.text.trim(),
        },
        file!.bytes,
        file!.media,
      );
      if (mounted) Navigator.pop(context, true);
    } catch (e) {
      if (mounted) setState(() => error = e);
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  void dispose() {
    title.dispose();
    publisher.dispose();
    version.dispose();
    url.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
    title: const Text('Tải tài liệu kiến thức'),
    content: SizedBox(
      width: 520,
      child: SingleChildScrollView(
        child: Form(
          key: form,
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              const Text(
                'PDF/TXT UTF-8, tối đa 10 MiB. Tài liệu cần được duyệt trước khi lập chỉ mục.',
              ),
              const SizedBox(height: 12),
              for (final field in [
                (title, 'Tên tài liệu', 300),
                (publisher, 'Nhà xuất bản', 300),
                (version, 'Phiên bản', 80),
              ])
                Padding(
                  padding: const EdgeInsets.only(bottom: 10),
                  child: TextFormField(
                    controller: field.$1,
                    enabled: !busy,
                    maxLength: field.$3,
                    decoration: InputDecoration(labelText: field.$2),
                    validator: (value) => value == null || value.trim().isEmpty
                        ? 'Vui lòng nhập ${field.$2.toLowerCase()}.'
                        : null,
                  ),
                ),
              TextFormField(
                controller: url,
                enabled: !busy,
                maxLength: 2000,
                decoration: const InputDecoration(
                  labelText: 'URL nguồn HTTPS (nếu có)',
                ),
                validator: (value) {
                  if (value == null || value.trim().isEmpty) return null;
                  final uri = Uri.tryParse(value.trim());
                  return uri?.scheme == 'https' &&
                          uri!.host.isNotEmpty &&
                          uri.userInfo.isEmpty
                      ? null
                      : 'Nhập URL HTTPS hợp lệ.';
                },
              ),
              OutlinedButton.icon(
                onPressed: busy || picking ? null : pick,
                icon: const Icon(Icons.attach_file),
                label: Text(
                  picking ? 'Đang chọn…' : file?.name ?? 'Chọn PDF hoặc TXT',
                ),
              ),
              if (file != null)
                Text('${(file!.bytes.length / 1024).toStringAsFixed(1)} KiB'),
              if (error != null) Text(friendlyError(error)),
            ],
          ),
        ),
      ),
    ),
    actions: [
      TextButton(
        onPressed: busy ? null : () => Navigator.pop(context),
        child: const Text('Hủy'),
      ),
      FilledButton(
        onPressed: busy || picking || file == null ? null : save,
        child: Text(busy ? 'Đang tải…' : 'Tải lên'),
      ),
    ],
  );
}

class SourceScreen extends StatefulWidget {
  final AppSession session;
  final String document, title;
  final int initialPage;
  const SourceScreen({
    super.key,
    required this.session,
    required this.document,
    required this.title,
    this.initialPage = 1,
  });
  @override
  State<SourceScreen> createState() => _SourceScreenState();
}

class _SourceScreenState extends State<SourceScreen>
    with WidgetsBindingObserver {
  Json? metadata;
  Uint8List? image;
  Object? error;
  late int page;
  int version = 0, imagePage = 0;
  bool loading = true, refreshing = false;
  Timer? poll, freshness;
  @override
  void initState() {
    super.initState();
    page = widget.initialPage;
    WidgetsBinding.instance.addObserver(this);
    unawaited(load());
    startPoll();
  }

  void startPoll() {
    poll?.cancel();
    poll = Timer.periodic(const Duration(seconds: 5), (_) {
      if (!refreshing) unawaited(load(keepImage: true));
    });
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) {
      unawaited(load());
      startPoll();
    } else {
      poll?.cancel();
      freshness?.cancel();
      version++;
      if (mounted)
        setState(() {
          metadata = null;
          image = null;
          loading = true;
        });
    }
  }

  Future<void> load({bool keepImage = false}) async {
    final current = ++version;
    refreshing = true;
    try {
      final data = object(
        await widget.session.call(
          'GET',
          '/api/knowledge/documents/${widget.document}/preview',
        ),
      );
      Uint8List? bytes;
      if (data['media_type'] == 'application/pdf') {
        final count = data['page_count'];
        if (count is! int ||
            count < 1 ||
            count > 200 ||
            page < 1 ||
            page > count)
          throw const ApiError(
            400,
            'INVALID_SOURCE',
            'Trang trích dẫn không khớp tài liệu.',
          );
        bytes = keepImage && imagePage == page && image != null
            ? image
            : await widget.session.previewPage(widget.document, page);
      } else if (data['media_type'] != 'text/plain' ||
          data['text'] is! String) {
        throw const ApiError(
          0,
          'INVALID_SOURCE',
          'Không đọc được tài liệu nguồn.',
        );
      }
      if (!mounted || current != version) return;
      setState(() {
        metadata = data;
        image = bytes;
        imagePage = page;
        error = null;
        loading = false;
      });
      freshness?.cancel();
      freshness = Timer(const Duration(seconds: 12), () {
        if (mounted)
          setState(() {
            metadata = null;
            image = null;
            error = const ApiError(
              0,
              'SOURCE_STALE',
              'Chưa xác nhận được nguồn còn hiệu lực. Tài liệu đã được ẩn.',
            );
          });
      });
    } catch (e) {
      if (mounted && current == version)
        setState(() {
          metadata = null;
          image = null;
          error = e;
          loading = false;
        });
    } finally {
      if (current == version) refreshing = false;
    }
  }

  void changePage(int next) {
    setState(() {
      page = next;
      image = null;
      loading = true;
    });
    unawaited(load());
  }

  @override
  void dispose() {
    poll?.cancel();
    freshness?.cancel();
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(
      title: Text(widget.title),
      actions: [
        IconButton(
          onPressed: load,
          tooltip: 'Kiểm tra lại nguồn',
          icon: const Icon(Icons.refresh),
        ),
      ],
    ),
    body: loading
        ? const Center(child: CircularProgressIndicator())
        : error != null
        ? ErrorPanel(error: error, retry: load)
        : metadata == null
        ? const SizedBox.shrink()
        : Column(
            children: [
              if (metadata!['media_type'] == 'application/pdf')
                Row(
                  mainAxisAlignment: MainAxisAlignment.center,
                  children: [
                    IconButton(
                      onPressed: page > 1 && !refreshing
                          ? () => changePage(page - 1)
                          : null,
                      tooltip: 'Trang PDF trước',
                      icon: const Icon(Icons.chevron_left),
                    ),
                    Text('Trang $page / ${metadata!['page_count']}'),
                    IconButton(
                      onPressed:
                          page < (metadata!['page_count'] as int) && !refreshing
                          ? () => changePage(page + 1)
                          : null,
                      tooltip: 'Trang PDF sau',
                      icon: const Icon(Icons.chevron_right),
                    ),
                  ],
                ),
              Expanded(
                child: image != null
                    ? InteractiveViewer(
                        minScale: 0.5,
                        maxScale: 5,
                        child: Center(
                          child: Image.memory(
                            image!,
                            fit: BoxFit.contain,
                            errorBuilder: (_, _, _) => const Text(
                              'Không hiển thị được ảnh trang PDF.',
                            ),
                          ),
                        ),
                      )
                    : Scrollbar(
                        child: SingleChildScrollView(
                          padding: const EdgeInsets.all(20),
                          child: SelectableText('${metadata!['text']}'),
                        ),
                      ),
              ),
            ],
          ),
  );
}
