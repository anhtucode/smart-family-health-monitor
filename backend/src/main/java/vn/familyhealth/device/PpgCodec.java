package vn.familyhealth.device;

import java.nio.ByteBuffer;
import java.security.*;
import java.util.*;

public final class PpgCodec {
    private PpgCodec() {}
    public static byte[] encode(List<DeviceProtocol.Sample> samples) {
        var buffer=ByteBuffer.allocate(Math.multiplyExact(samples.size(),8));
        for(var sample:samples) buffer.putInt(sample.red()).putInt(sample.ir());
        return buffer.array();
    }
    public static String checksum(byte[] bytes) {
        try { return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(bytes)); }
        catch(NoSuchAlgorithmException e) { throw new IllegalStateException(e); }
    }
    public static List<DeviceProtocol.Sample> decode(byte[] bytes) {
        if(bytes.length%8!=0) throw new IllegalArgumentException("Invalid RED/IR payload length");
        var samples=new ArrayList<DeviceProtocol.Sample>();var buffer=ByteBuffer.wrap(bytes);
        while(buffer.hasRemaining()) samples.add(new DeviceProtocol.Sample(buffer.getInt(),buffer.getInt()));
        return samples;
    }
}
