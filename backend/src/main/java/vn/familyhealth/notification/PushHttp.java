package vn.familyhealth.notification;

import java.io.*;
import java.net.http.*;
import java.nio.charset.StandardCharsets;
import java.nio.ByteBuffer;
import java.time.Duration;
import java.util.List;
import java.util.concurrent.*;
import java.util.concurrent.Flow;

final class PushHttp {
    private PushHttp() {}
    static HttpClient client() { return HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(3)).followRedirects(HttpClient.Redirect.NEVER).build(); }
    record Response(int status,String body,HttpHeaders headers) {}
    static Response send(HttpClient client,HttpRequest request) throws IOException,InterruptedException {
        return send(client,request,Duration.ofSeconds(8));
    }
    static Response send(HttpClient client,HttpRequest request,Duration timeout) throws IOException,InterruptedException {
        var future=client.sendAsync(request,info->new LimitedBody());
        try {
            var response=future.get(timeout.toMillis(),TimeUnit.MILLISECONDS);
            return new Response(response.statusCode(),new String(response.body(),StandardCharsets.UTF_8),response.headers());
        } catch(TimeoutException e) { future.cancel(true);throw new IOException("Provider response timed out"); }
        catch(ExecutionException e) { throw new IOException("Provider transport failed",e.getCause()); }
        catch(InterruptedException e) { future.cancel(true);throw e; }
    }
    private static final class LimitedBody implements HttpResponse.BodySubscriber<byte[]> {
        private final CompletableFuture<byte[]> body=new CompletableFuture<>();private final ByteArrayOutputStream bytes=new ByteArrayOutputStream();
        private Flow.Subscription subscription;
        @Override public CompletionStage<byte[]> getBody() { return body; }
        @Override public void onSubscribe(Flow.Subscription value) { subscription=value;value.request(1); }
        @Override public void onNext(List<ByteBuffer> buffers) {
            for(var buffer:buffers) {
                if(buffer.remaining()>65536-bytes.size()) { subscription.cancel();body.completeExceptionally(new IOException("Provider response too large"));return; }
                byte[] part=new byte[buffer.remaining()];buffer.get(part);bytes.writeBytes(part);
            }
            subscription.request(1);
        }
        @Override public void onError(Throwable error) { body.completeExceptionally(error); }
        @Override public void onComplete() { body.complete(bytes.toByteArray()); }
    }
}
