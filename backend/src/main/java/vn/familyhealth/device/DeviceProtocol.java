package vn.familyhealth.device;

import java.time.OffsetDateTime;
import java.util.UUID;
import java.util.List;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;

/** MQTT v1 DTOs. JSON field names intentionally match the architecture document. */
public final class DeviceProtocol {
    private DeviceProtocol() {}
    public record Status(@NotNull @Min(1) @Max(1) Integer schema_version,@NotNull UUID device_id,
                         @NotNull UUID connection_id,@NotNull @Pattern(regexp="ONLINE|OFFLINE") String connection_state,
                         OffsetDateTime occurred_at,@Size(max=80) String firmware_version) {}
    public record Ack(@NotNull @Min(1) @Max(1) Integer schema_version,@NotNull UUID device_id,
                      @NotNull UUID command_id,@NotNull UUID assignment_id,@NotNull UUID session_id,
                      @NotNull Boolean accepted,@NotNull OffsetDateTime occurred_at) {}
    public record Measurement(@NotNull @Min(1) @Max(1) Integer schema_version,@NotNull UUID device_id,
                              @NotNull UUID assignment_id,@NotNull UUID session_id,
                              @NotBlank @Size(max=120) String message_id,@NotNull @Min(0) Long sequence_no,
                              @NotNull OffsetDateTime measured_at,Double heart_rate,Double spo2,
                              @NotNull @Pattern(regexp="VALID|INVALID|UNCERTAIN") String quality,@NotNull Boolean contact_detected) {}
    public record Sample(@NotNull @Min(0) Integer red,@NotNull @Min(0) Integer ir) {}
    public record PpgChunk(@NotNull @Min(1) @Max(1) Integer schema_version,@NotNull UUID device_id,
                           @NotNull UUID session_id,@NotNull UUID recording_id,@NotNull @Min(0) Long chunk_sequence,
                           @NotNull @Positive Double sample_rate_hz,@NotNull @Min(0) Long start_sample_offset,
                           @NotNull OffsetDateTime measured_start_at,@NotNull @Min(1) @Max(4096) Integer sample_count,
                           @NotNull @Size(min=1,max=4096) List<@NotNull @Valid Sample> samples,
                           @NotBlank @Pattern(regexp="[a-f0-9]{64}") String checksum,
                           @NotNull Boolean is_final,Long total_sample_count) {}
}
