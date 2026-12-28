# Chuẩn bị và build Android

Đã cài Android SDK và build APK debug ngày 13/12/2026 sau khi người dùng đồng ý. [FamilyHealth-debug.apk](../output/FamilyHealth-debug.apk) dùng toàn bộ mã Flutter hiện có, kết nối Backend HTTPS local và CA riêng. [Báo cáo APK](../output/android-apk-verification.json) xác minh chữ ký, manifest, CA và 49 tệp nguồn. Đã chạy APK trên emulator Android 11, kiểm chứng đăng ký, tạo hồ sơ, cập nhật tên tài khoản, đăng xuất/đăng nhập lại qua HTTPS. [Báo cáo native](../output/android-native-final-logout.json) đối chiếu PostgreSQL và xác nhận hai phiên thử đã bị thu hồi. Chưa thử điện thoại thật. Bản Windows và cấu hình AI giữ nguyên.

APK phiên bản 0.1.0+1, application ID `vn.familyhealth.family_health`, min SDK 24 (Android 7), target SDK 36. Gói universal có `arm64-v8a`, `armeabi-v7a`, `x86_64`, dung lượng 160.522.929 byte (khoảng 153 MiB). [SHA256](../output/FamilyHealth-debug.apk.sha256) dùng để kiểm tra tệp khi sao chép.

## Đã chuẩn bị

- Gradle 9.5.0 đã chạy `--version` bằng JDK 21 của dự án. Wrapper JAR/distribution ZIP được ghim SHA-256 chính thức trong `tools/gradle-runtime.json` và Wrapper properties.
- AGP 9.3.1/Kotlin 2.4.20 giữ theo template Flutter; API 36, Build Tools 36.0.0 và NDK 28.2.13676358 đã build APK thành công. Gradle cài thêm Platform 34 revision 3 cho plugin, dùng cùng license đã chấp thuận.
- Gradle heap giảm từ 8 xuống 2 GiB, tối đa 2 worker, không giữ daemon; Kotlin compiler chạy cùng tiến trình để hạn chế RAM.
- `tools/prepare_android_build.py` sao chép đủ `lib/`, assets và platform Android, đối chiếu SHA-256 từng file, kèm `package_config.json` đã đổi rootUri và `package_graph.json`. Snapshot ở `.runtime/android-build/`, giữ nguyên Windows gốc. Không sao chép key.properties/keystore hoặc dữ liệu private.
- Snapshot chỉ có target Android để Flutter không tạo symlink plugin Windows trong lần build này. Không thay Developer Mode, cấu hình Flutter toàn user hoặc SDK Flutter. Giữ đủ chức năng mã dùng chung, gồm file picker Android thật.
- Registry có `file_selector_android`, `firebase_core` và `firebase_messaging`; các plugin đã qua compile APK. [Nhận Push Android và cấu hình public](android-push.md) có source/coordinator tests, chưa xác nhận khởi tạo Firebase hoặc nhận Push thực.

## SDK và giấy phép

Google yêu cầu chấp nhận giấy phép SDK. [Điều khoản](https://developer.android.com/studio#terms-and-conditions), [hướng dẫn license](https://developer.android.com/tools/sdkmanager#accept_licenses).

Kế hoạch: [android-sdk-plan.json](../tools/android-sdk-plan.json). Bản điều khoản từ metadata Google: [android-sdk-license.txt](../output/android-sdk-license.txt). **Đã được người dùng đồng ý cài sau khi giải thích giấy phép; đã cài đủ năm gói SDK.** [Báo cáo SDK](../output/android-toolchain-verification.json) xác minh revision và license record. Bootstrap mặc định chỉ in kế hoạch; `--install` không có `--accept-sdk-license` phải bị từ chối trước khi tải SDK.

Lần cài trước bị chặn vì chưa có đồng ý giấy phép. Sau xác nhận “vậy cài đi”, bước này đã thực hiện thành công. Đã sửa đường dẫn staging quá dài trên Windows và chuyển sang Android CLI chính thức đi kèm Command-line Tools 24.0, dùng ID gói dạng slash và tắt metrics cho lệnh cài. Snapshot Android vẫn chứa đầy đủ mã dùng chung; build APK được kiểm chứng riêng với SDK đã cài.

| Package | Phiên bản |
|---|---|
| Command-line Tools | 24.0 |
| Android platform | API 36, revision 2 |
| Build Tools | 36.0.0 |
| Platform Tools | 37.0.3 stable |
| NDK | 28.2.13676358 / r28c |

Tổng archive khoảng 982 MiB, cộng dung lượng giải nén/cache. SDK ở `.tools/android-sdk`, Android user/cache ở `.tools/android-user`, Gradle cache ở `.tools/gradle`. Không cài Android Studio, Windows SDK/MSVC, service hoặc sửa môi trường hệ thống.

Chuẩn bị không chấp nhận license:

```powershell
.tools/firmware-venv/Scripts/python.exe tools/bootstrap_android.py
.tools/firmware-venv/Scripts/python.exe tools/prepare_gradle.py
powershell -NoProfile -File scripts/gradle.ps1 --version --no-daemon
.tools/firmware-venv/Scripts/python.exe tools/prepare_android_build.py
.tools/firmware-venv/Scripts/python.exe tools/refresh_android_plugins.py
```

Chỉ sau khi người vận hành chấp thuận giấy phép đã lưu:

```powershell
.tools/firmware-venv/Scripts/python.exe tools/bootstrap_android.py --install --accept-sdk-license
powershell -NoProfile -File scripts/android.ps1 -Action doctor
powershell -NoProfile -File scripts/android.ps1 -Action build-debug
```

Bootstrap kiểm lại nội dung license từ Google trước khi cài, dùng Android CLI chính thức trên stable channel, kiểm revision từng package/license record. SHA-1 archive từ metadata được ghi rõ là SHA-1. Command-line Tools được tính thêm SHA-256 và manifest file sau khi kiểm archive. [Tài liệu Android CLI](https://developer.android.com/tools/agents/android-cli) mô tả `android sdk` và cờ `--no-metrics`.

## Cài và kết nối APK thử nghiệm

APK debug dùng cấu hình `https://localhost:8443` và asset public `assets/local-ca.pem` do Backend sinh. Bộ đóng gói xác minh asset CA và từ chối tệp private key trong APK. Chưa xác minh kết nối API từ Android. Health endpoint không phải giao diện ứng dụng.

Trên điện thoại, localhost là điện thoại. Khi người dùng đã kết nối/cho phép USB debugging, có thể chuyển tiếp đúng cổng:

```powershell
# Mở Mo_ung_dung.cmd trên máy để dùng backend local hiện tại.
# Kết nối USB, bật USB debugging và chấp thuận máy tính trên điện thoại trước.
.tools/android-sdk/platform-tools/adb.exe devices -l
.tools/android-sdk/platform-tools/adb.exe -s <device-id> install -r output/FamilyHealth-debug.apk
.tools/android-sdk/platform-tools/adb.exe -s <device-id> reverse tcp:8443 tcp:8443
```

Mở **Smart Family Health** trên điện thoại rồi thử đăng ký/đăng nhập. Khi dùng bản local này, giữ USB và backend đang chạy. Có thể chép APK sang điện thoại để cài thủ công, nhưng kết nối `localhost:8443` vẫn cần cổng USB được chuyển tiếp. Đây chưa phải APK kết nối máy chủ Internet.

Lúc đầu ADB chưa nhận thiết bị nào. Sau đó đã tạo emulator riêng của dự án, cài APK và kiểm chứng UI native trên Android 11 API 30 x86_64. Chưa cài APK lên điện thoại thật; không thay driver hoặc tính năng Windows. Bản debug chưa phải release có signing key riêng hoặc gói phát hành store.

`scripts/android.ps1 -Action build-debug` tự gọi `tools/package_android.py` sau build thành công để xuất APK, checksum và báo cáo. Bộ kiểm chứng chấp nhận đúng các thuộc tính build mà Flutter tạo trong `local.properties`, đồng thời giữ kiểm tra hash cho mã nguồn và metadata dependency còn lại.

Build mặc định giữ Push chưa cấu hình. Khi có public Firebase options của app đã đăng ký, có thể truyền `-FirebaseConfig .runtime/firebase-client-options.json` vào `scripts/android.ps1 -Action build-debug`; native resources và Dart defines được tạo từ cùng bốn giá trị, không chứa service-account key. Xem [luồng và giới hạn Push](android-push.md).

## Build cho máy chủ HTTPS

Khi có URL API thật, dùng `-Origin` để tạo APK dành cho máy chủ đó. Lệnh `plan` chỉ kiểm tra cấu hình và in kế hoạch. Thay URL ví dụ bên dưới bằng URL được cấp sau khi triển khai; ví dụ này không xác nhận đã có máy chủ.

```powershell
powershell -NoProfile -File scripts/android.ps1 -Action plan -Origin https://api.example.test
powershell -NoProfile -File scripts/android.ps1 -Action build-debug -Origin https://api.example.test
```

Chỉ chấp nhận HTTPS origin, không có tài khoản/mật khẩu, đường dẫn, query hoặc fragment. Bản server mặc định dùng CA hệ thống, không truyền `API_CA_ASSET` dù public CA local vẫn có trong bộ assets dùng chung. Lab dùng CA riêng có thể thêm `-TrustProjectCa`. Có thể kết hợp `-FirebaseConfig` như bản local.

Bản server xuất thành `output/FamilyHealth-server-debug.apk` và báo cáo `output/android-server-apk-verification.json`; APK local `output/FamilyHealth-debug.apk` được giữ nguyên. Bản kiểm tra với `-VerificationOnly` dùng tên `FamilyHealth-server-build-check.apk` và báo cáo riêng, không được xem là bản đã kết nối cloud.

`tools/build_android.py` giữ khóa trong suốt build, ghi receipt chứa lệnh Flutter, origin, cấu hình CA, snapshot nguồn và SHA256 của APK sau build thành công. Bộ đóng gói kiểm lại các giá trị này trước khi xuất. Receipt không khớp origin, CA hoặc hash APK bị từ chối. Việc build chỉ xác minh biên dịch và cấu hình; kiểm thử đăng nhập, WSS, AI và Push trên Android vẫn cần thiết bị thật hoặc emulator được kiểm chứng.

[Kiểm chứng profile server](../output/android-server-profile-verification.json) đã đạt sáu kiểm thử cấu hình, build APK với profile CA hệ thống trên loopback và từ chối ba receipt sai origin/cờ CA/hash APK. APK local và báo cáo Windows không đổi. APK kiểm chứng dùng tên riêng, chưa được cài hoặc kết nối tới cloud. Snapshot đã build cũng được tái sử dụng khi Flutter chỉ cập nhật các thuộc tính build hợp lệ, tránh tạo bản sao mới không cần thiết.

## Kiểm chứng Android bằng emulator

Đã cài Emulator 37.3.10 và AOSP API 30 x86_64 revision 11 trong `.tools/android-sdk`, cùng đúng nội dung giấy phép SDK đã được chấp thuận. [Metadata cài đặt](../output/android-emulator-toolchain.json) kiểm tra revision từ `package.xml`; ảnh Google này có `source.properties` cũ ghi revision 10 và khác biệt đó được ghi rõ trong báo cáo. Emulator xác nhận WHPX dùng được; không bật Windows features hoặc cài hypervisor driver.

AVD riêng `family_health_80b9864b_api30` chạy headless với 2 GiB RAM và 2 core. Đã cài chính APK có SHA256 trong [báo cáo cài trên emulator](../output/android-native/installation.json), chuyển tiếp cổng 8443 và mở activity thật. [Ảnh đăng nhập](../output/android-native/login.png), [hồ sơ tạo từ Android](../output/android-native/profile-created.png) và [tên tài khoản đã cập nhật](../output/android-native/account-updated.png) được chụp bằng ADB từ Android, kèm cây UI.

Các thao tác dùng tài khoản và hồ sơ tổng hợp riêng. [Đối chiếu cuối](../output/android-native-final-logout.json) xác nhận user/profile/manager grant lưu đúng, hồ sơ còn sau đăng nhập lại, hai auth session đều revoked và không có quyền knowledge admin mặc định. Mật khẩu fixture ở runtime private, không nằm trong báo cáo. Emulator đã dừng sau lần thử để trả RAM, các controller local được giữ lại.

Phạm vi này chưa kiểm chứng monitoring/PPG, AI/RAG, file picker hoặc Push trên Android, chưa thay thế thử nghiệm điện thoại, cảm biến thật và URL API cloud. AOSP image của lần thử chưa dùng để kiểm chứng FCM.

Các công cụ phục vụ tái hiện trên máy phát triển:

```powershell
.tools/firmware-venv/Scripts/python.exe tools/android_runtime.py start
# Trong terminal khác, sau khi status báo boot_complete=true:
.tools/firmware-venv/Scripts/python.exe tools/android_runtime.py status
.tools/firmware-venv/Scripts/python.exe tools/android_runtime.py install
.tools/firmware-venv/Scripts/python.exe tools/android_runtime.py capture --name first-frame
.tools/firmware-venv/Scripts/python.exe tools/android_runtime.py stop
```

`start` chạy tới khi emulator dừng. Chỉ thao tác ADB khi AVD name khớp dự án; công cụ không chọn điện thoại khác. Tool đọc UI dùng UTF-8 để giữ đúng nhãn tiếng Việt và che nội dung trường mật khẩu trong XML.

Nguồn: [AGP 9.3](https://developer.android.com/build/releases/agp-9-3-0-release-notes), [Gradle Wrapper](https://docs.gradle.org/9.5.0/userguide/gradle_wrapper.html), [Flutter Android](https://docs.flutter.dev/platform-integration/android/setup).
