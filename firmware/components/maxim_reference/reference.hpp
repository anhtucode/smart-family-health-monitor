#pragma once
#include <cstdint>
// Narrow interface avoids duplicating upstream header's private static buffers
// in consumers. The implementation and license remain in spo2_algorithm.cpp/.h.
void maxim_heart_rate_and_oxygen_saturation(uint32_t* ir,int32_t count,uint32_t* red,
    int32_t* spo2,int8_t* validSpo2,int32_t* heartRate,int8_t* validHeartRate);
