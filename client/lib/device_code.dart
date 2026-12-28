const enrollmentPrefix = 'family-health:claim:v1:';

String? enrollmentToken(String value) {
  if (value.length != 43 || !RegExp(r'^[A-Za-z0-9_-]{43}$').hasMatch(value))
    return null;
  return value;
}

String? qrEnrollmentToken(String payload) {
  if (!payload.startsWith(enrollmentPrefix)) return null;
  return enrollmentToken(payload.substring(enrollmentPrefix.length));
}
