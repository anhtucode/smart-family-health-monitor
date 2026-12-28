package vn.familyhealth.shared;

import java.io.*;
import java.net.http.*;
import java.nio.ByteBuffer;
import java.time.Duration;
import java.util.List;
import java.util.concurrent.*;
import java.util.concurrent.Flow;

/** Bounds the entire response (including a stalled body), with no redirects. */
public final class LimitedHttp {
    private LimitedHttp() {}
    public static HttpClient client() { return HttpClient.newBuilder().version(HttpClient.Version.HTTP_1_1).connectTimeout(Duration.ofSeconds(3)).followRedirects(HttpClient.Redirect.NEVER).build(); }
    public static HttpResponse<byte[]> send(HttpClient client,HttpRequest request,Duration timeout,int maxBytes) throws IOException,InterruptedException {
        var future=client.sendAsync(request,info->new Body(maxBytes));
        try { return future.get(timeout.toMillis(),TimeUnit.MILLISECONDS); }
        catch(TimeoutException|ExecutionException e) { future.cancel(true);throw new IOException("Upstream unavailable",e); }
        catch(InterruptedException e) { future.cancel(true);throw e; }
    }
    private static final class Body implements HttpResponse.BodySubscriber<byte[]> {
        private final int max;private final CompletableFuture<byte[]> result=new CompletableFuture<>();private final ByteArrayOutputStream bytes=new ByteArrayOutputStream();private Flow.Subscription subscription;
        Body(int max) { this.max=max; }
        public CompletionStage<byte[]> getBody() { return result; }
        public void onSubscribe(Flow.Subscription s) { subscription=s;s.request(1); }
        public void onNext(List<ByteBuffer> buffers) {
            for(var b:buffers) { if(b.remaining()>max-bytes.size()) { subscription.cancel();result.completeExceptionally(new IOException("Response too large"));return; }
                byte[] data=new byte[b.remaining()];b.get(data);bytes.writeBytes(data); }
            subscription.request(1);
        }
        public void onError(Throwable e) { result.completeExceptionally(e); }
        public void onComplete() { result.complete(bytes.toByteArray()); }
    }
}
