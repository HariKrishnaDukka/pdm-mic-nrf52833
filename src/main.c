// /*
//  * PDM Microphone (MP34DT01-P) capture using Zephyr dmic driver
//  * Board: nRF52833 DK
//  * SDK  : nRF Connect SDK 2.7.0
//  */

// #include <zephyr/kernel.h>
// #include <zephyr/device.h>
// #include <zephyr/audio/dmic.h>
// #include <zephyr/sys/printk.h>
// #include <string.h>

// #include <zephyr/drivers/uart.h>

// #define UART_DEVICE_NODE DT_CHOSEN(zephyr_console)
// static const struct device *uart_dev;

// #define SAMPLE_RATE_HZ      16000
// #define SAMPLE_BIT_WIDTH    16
// #define BYTES_PER_SAMPLE    sizeof(int16_t)

// /* Block size: how many samples per DMA block */
// #define BLOCK_SIZE(_rate, _bytes) \
//     (((_rate) / 10) * (_bytes))   /* 100ms worth of samples per block */

// #define BLOCK_COUNT   8

// K_MEM_SLAB_DEFINE_STATIC(mem_slab, BLOCK_SIZE(SAMPLE_RATE_HZ, BYTES_PER_SAMPLE),
//                           BLOCK_COUNT, 4);

// #define FRAME_SYNC0   0xAA
// #define FRAME_SYNC1   0x55

// static void send_byte(uint8_t b)
// {
//     uart_poll_out(uart_dev, b);
// }

// static void send_frame(const int16_t *data, size_t num_samples)
// {
//     uint16_t byte_len = (uint16_t)(num_samples * sizeof(int16_t));
//     uint8_t checksum = 0;
//     const uint8_t *bytes = (const uint8_t *)data;

//     send_byte(FRAME_SYNC0);
//     send_byte(FRAME_SYNC1);
//     send_byte((uint8_t)(byte_len & 0xFF));
//     send_byte((uint8_t)((byte_len >> 8) & 0xFF));

//     for (uint16_t i = 0; i < byte_len; i++) {
//         send_byte(bytes[i]);
//         checksum ^= bytes[i];
//     }
//     send_byte(checksum);
// }
// int main(void)
// {
//     const struct device *const dmic_dev = DEVICE_DT_GET(DT_NODELABEL(pdm0));

//     if (!device_is_ready(dmic_dev)) {
//         printk("ERROR: dmic device not ready\n");
//         return 0;
//     }
//     uart_dev = DEVICE_DT_GET(UART_DEVICE_NODE);
// if (!device_is_ready(uart_dev)) {
//     printk("ERROR: UART device not ready\n");
//     return 0;
// }

//     struct pcm_stream_cfg stream = {
//         .pcm_width = SAMPLE_BIT_WIDTH,
//         .mem_slab  = &mem_slab,
//     };

//     struct dmic_cfg cfg = {
//         .io = {
//             .min_pdm_clk_freq = 1000000,
//             .max_pdm_clk_freq = 3500000,
//             .min_pdm_clk_dc   = 40,
//             .max_pdm_clk_dc   = 60,
//         },
//         .streams = &stream,
//         .channel = {
//     .req_num_streams = 1,
//     .req_num_chan    = 1,
//     .req_chan_map_lo = dmic_build_channel_map(0, 0, PDM_CHAN_LEFT),
// },
//     };

//     cfg.streams[0].pcm_rate  = SAMPLE_RATE_HZ;
//     cfg.streams[0].block_size = BLOCK_SIZE(SAMPLE_RATE_HZ, BYTES_PER_SAMPLE);

//     int ret = dmic_configure(dmic_dev, &cfg);
//     if (ret < 0) {
//         printk("ERROR: dmic_configure failed: %d\n", ret);
//         return 0;
//     }

//     ret = dmic_trigger(dmic_dev, DMIC_TRIGGER_START);
//     if (ret < 0) {
//         printk("ERROR: dmic_trigger START failed: %d\n", ret);
//         return 0;
//     }

//     printk("PDM mic capture started (MP34DT01-P, 16kHz mono)\n");

//     while (1) {
//         void *buffer;
//         uint32_t size;

//         ret = dmic_read(dmic_dev, 0, &buffer, &size, 500);
//         if (ret < 0) {
//             printk("ERROR: dmic_read failed: %d\n", ret);
//             continue;
//         }

//         send_frame((int16_t *)buffer, size / sizeof(int16_t));

//         k_mem_slab_free(&mem_slab, buffer);
//     }

//     return 0;
// }

/*
 * PDM Microphone (MP34DT01-P) capture using Zephyr dmic driver
 * Board: nRF52833 DK (PCA10100)
 * SDK  : nRF Connect SDK 2.7.0
 *
 * Wiring:
 *   Mic CLK  -> P0.26
 *   Mic DOUT -> P0.27
 *   Mic SEL  -> GND (Left channel, data valid on rising edge)
 *
 * LED status:
 *   LED1 (led0) - not used here, reserved
 *   LED2 (led1) - toggles every time a PDM block is received (heartbeat)
 *   LED3 (led2) - ON when block peak amplitude > THRESHOLD_LOW  (any signal)
 *   LED4 (led3) - ON when block peak amplitude > THRESHOLD_HIGH (loud signal)
 */
 
#include <zephyr/kernel.h>
#include <zephyr/device.h>
#include <zephyr/audio/dmic.h>
#include <zephyr/drivers/gpio.h>
#include <zephyr/drivers/uart.h>
#include <zephyr/sys/printk.h>
#include <string.h>
 
/* ---------------- Audio config ---------------- */
#define SAMPLE_RATE_HZ      16000
#define SAMPLE_BIT_WIDTH    16
#define BYTES_PER_SAMPLE    sizeof(int16_t)
 
#define BLOCK_SIZE(_rate, _bytes) \
    (((_rate) / 10) * (_bytes))   /* 100ms worth of samples per block */
 
#define BLOCK_COUNT   8
 
K_MEM_SLAB_DEFINE_STATIC(mem_slab, BLOCK_SIZE(SAMPLE_RATE_HZ, BYTES_PER_SAMPLE),
                          BLOCK_COUNT, 4);
 
/* ---------------- UART frame format ---------------- */
#define FRAME_SYNC0   0xAA
#define FRAME_SYNC1   0x55
 
#define UART_DEVICE_NODE DT_CHOSEN(zephyr_console)
static const struct device *uart_dev;
 
/* ---------------- LED status ---------------- */
#define LED2_NODE DT_ALIAS(led1)
#define LED3_NODE DT_ALIAS(led2)
#define LED4_NODE DT_ALIAS(led3)
 
static const struct gpio_dt_spec led2 = GPIO_DT_SPEC_GET(LED2_NODE, gpios);
static const struct gpio_dt_spec led3 = GPIO_DT_SPEC_GET(LED3_NODE, gpios);
static const struct gpio_dt_spec led4 = GPIO_DT_SPEC_GET(LED4_NODE, gpios);
 
#define THRESHOLD_LOW   2000
#define THRESHOLD_HIGH  8000
 
/* ---------------- UART raw send helpers ---------------- */
static void send_byte(uint8_t b)
{
    uart_poll_out(uart_dev, b);
}
 
static void send_frame(const int16_t *data, size_t num_samples)
{
    uint16_t byte_len = (uint16_t)(num_samples * sizeof(int16_t));
    uint8_t checksum = 0;
    const uint8_t *bytes = (const uint8_t *)data;
 
    send_byte(FRAME_SYNC0);
    send_byte(FRAME_SYNC1);
    send_byte((uint8_t)(byte_len & 0xFF));
    send_byte((uint8_t)((byte_len >> 8) & 0xFF));
 
    for (uint16_t i = 0; i < byte_len; i++) {
        send_byte(bytes[i]);
        checksum ^= bytes[i];
    }
    send_byte(checksum);
}
 
int main(void)
{
    int ret;
 
    /* ---- UART setup ---- */
    uart_dev = DEVICE_DT_GET(UART_DEVICE_NODE);
    if (!device_is_ready(uart_dev)) {
        printk("ERROR: UART device not ready\n");
        return 0;
    }
 
    /* ---- LED setup ---- */
    if (!gpio_is_ready_dt(&led2) || !gpio_is_ready_dt(&led3) || !gpio_is_ready_dt(&led4)) {
        printk("ERROR: LED GPIOs not ready\n");
        return 0;
    }
    gpio_pin_configure_dt(&led2, GPIO_OUTPUT_INACTIVE);
    gpio_pin_configure_dt(&led3, GPIO_OUTPUT_INACTIVE);
    gpio_pin_configure_dt(&led4, GPIO_OUTPUT_INACTIVE);
 
    /* ---- DMIC / PDM setup ---- */
    const struct device *const dmic_dev = DEVICE_DT_GET(DT_NODELABEL(pdm0));
 
    if (!device_is_ready(dmic_dev)) {
        printk("ERROR: dmic device not ready\n");
        return 0;
    }
 
    struct pcm_stream_cfg stream = { 0 };
    stream.pcm_rate   = SAMPLE_RATE_HZ;
    stream.pcm_width  = SAMPLE_BIT_WIDTH;
    stream.block_size = BLOCK_SIZE(SAMPLE_RATE_HZ, BYTES_PER_SAMPLE);
    stream.mem_slab   = &mem_slab;
 
    struct dmic_cfg cfg = { 0 };
    cfg.io.min_pdm_clk_freq = 1000000;
    cfg.io.max_pdm_clk_freq = 1100000;   /* narrow, stable range (matches known-good config) */
    cfg.io.min_pdm_clk_dc   = 40;
    cfg.io.max_pdm_clk_dc   = 60;
 
    cfg.streams = &stream;
 
    cfg.channel.req_num_streams = 1;
    cfg.channel.req_num_chan    = 1;
 
    /* SEL tied to GND -> try RIGHT channel mapping first (matches known-good config).
     * If this produces silence/no signal, switch to PDM_CHAN_LEFT and retest. */
    cfg.channel.req_chan_map_lo = dmic_build_channel_map(0, 0, PDM_CHAN_RIGHT);
 
    ret = dmic_configure(dmic_dev, &cfg);
    if (ret < 0) {
        printk("ERROR: dmic_configure failed: %d\n", ret);
        return 0;
    }
 
    ret = dmic_trigger(dmic_dev, DMIC_TRIGGER_START);
    if (ret < 0) {
        printk("ERROR: dmic_trigger START failed: %d\n", ret);
        return 0;
    }
 
    printk("PDM mic capture started (MP34DT01-P, 16kHz mono)\n");
 
    while (1) {
        void *buffer;
        uint32_t size;
 
        ret = dmic_read(dmic_dev, 0, &buffer, &size, 500);
        if (ret < 0) {
            printk("ERROR: dmic_read failed: %d\n", ret);
            continue;
        }
 
        int16_t *pcm = (int16_t *)buffer;
        size_t num_samples = size / sizeof(int16_t);
 
        /* Compute peak amplitude for this block */
        int16_t peak = 0;
        for (size_t i = 0; i < num_samples; i++) {
            int16_t abs_val = (pcm[i] < 0) ? (int16_t)(-pcm[i]) : pcm[i];
            if (abs_val > peak) {
                peak = abs_val;
            }
        }
 
        /* Update LED status */
        gpio_pin_toggle_dt(&led2);                      /* heartbeat */
        gpio_pin_set_dt(&led3, peak > THRESHOLD_LOW);    /* any signal */
        gpio_pin_set_dt(&led4, peak > THRESHOLD_HIGH);   /* loud signal */
 
        /* Stream raw PCM over UART, framed */
        send_frame(pcm, num_samples);
 
        k_mem_slab_free(&mem_slab, buffer);
    }
 
    return 0;
}
 
