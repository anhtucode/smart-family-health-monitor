idf_component_register(SRCS "main.cpp" "sensor.cpp" "config.cpp" INCLUDE_DIRS "."
    REQUIRES device_core driver esp_wifi esp_event esp_netif esp_timer esp_system nvs_flash mqtt mbedtls json lwip)
