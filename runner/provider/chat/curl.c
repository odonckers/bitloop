// ABI bridge for libcurl's variadic options and push callback. One easy handle
// per request. Blood owns request policy, framing, events and error mapping.
#include <curl/curl.h>
#include <errno.h>
#include <poll.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

struct transfer {
  CURL *easy;
  CURLM *multi;
  struct curl_slist *headers;
  unsigned char bytes[CURL_MAX_WRITE_SIZE];
  size_t used, error_len;
  unsigned char error[65536];
  int attached, paused, ended, cancel;
  CURLcode result;
};

void heme_chat_close(uint64_t handle) {
  struct transfer *t = (void *)(uintptr_t)handle;
  if (!t) return;
  if (t->attached) curl_multi_remove_handle(t->multi, t->easy);
  if (t->easy) curl_easy_cleanup(t->easy);
  if (t->multi) curl_multi_cleanup(t->multi);
  for (struct curl_slist *p = t->headers; p; p = p->next) {
    size_t n = strlen(p->data);
    volatile char *v = p->data;
    while (n) v[--n] = 0;
  }
  curl_slist_free_all(t->headers);
  free(t);
}

static size_t receive(char *buf, size_t size, size_t count, void *ctx) {
  struct transfer *t = ctx;
  long status = 0;
  if (curl_easy_getinfo(t->easy, CURLINFO_RESPONSE_CODE, &status) != CURLE_OK) return 0;
  if (status >= 300) {
    if (size != 1 || count > sizeof t->error - t->error_len) {
      t->error_len = 0;
      return 0;
    }
    memcpy(t->error + t->error_len, buf, count);
    t->error_len += count;
    return count;
  }
  if (t->used) {
    t->paused = 1;
    return CURL_WRITEFUNC_PAUSE;
  }
  if (size != 1 || count > sizeof t->bytes) return 0;
  memcpy(t->bytes, buf, count);
  t->used = count;
  return count;
}

int32_t heme_chat_header(uint64_t handle, const char *line) {
  struct transfer *t = (void *)(uintptr_t)handle;
  struct curl_slist *headers = curl_slist_append(t->headers, line);
  if (!headers) return 0;
  t->headers = headers;
  return 1;
}

#define SET(key, val) if (curl_easy_setopt(t->easy, key, val) != CURLE_OK) goto failed
uint64_t heme_chat_open(const char *url, const unsigned char *body, size_t len, int32_t cancel) {
  struct transfer *t = calloc(1, sizeof *t);
  if (!t) return 0;
  t->easy = curl_easy_init();
  t->multi = curl_multi_init();
  if (!t->easy || !t->multi) goto failed;
  t->cancel = cancel;
  SET(CURLOPT_URL, url);
  SET(CURLOPT_FOLLOWLOCATION, 0L);
  SET(CURLOPT_SSL_VERIFYPEER, 1L);
  SET(CURLOPT_SSL_VERIFYHOST, 2L);
  SET(CURLOPT_PROXY, "");
  SET(CURLOPT_NOSIGNAL, 1L);
  SET(CURLOPT_CONNECTTIMEOUT_MS, 15000L);
  SET(CURLOPT_LOW_SPEED_TIME, 120L);
  SET(CURLOPT_LOW_SPEED_LIMIT, 1L);
  SET(CURLOPT_POSTFIELDSIZE_LARGE, (curl_off_t)len);
  SET(CURLOPT_COPYPOSTFIELDS, (const char *)body);
  SET(CURLOPT_WRITEFUNCTION, receive);
  SET(CURLOPT_WRITEDATA, t);
  return (uint64_t)(uintptr_t)t;
failed:
  heme_chat_close((uint64_t)(uintptr_t)t);
  return 0;
}

// Only the Blood adapter's fixed list of retry headers crosses the ABI.
uint64_t heme_chat_response(uint64_t handle, const char *name, unsigned char *buf, size_t cap) {
  struct transfer *t = (void *)(uintptr_t)handle;
  struct curl_header *header = NULL;
  if (curl_easy_header(t->easy, name, 0, CURLH_HEADER, -1, &header) != CURLHE_OK) return 0;
  size_t len = strlen(header->value);
  if (len > cap) return 0;
  memcpy(buf, header->value, len);
  return len;
}

int32_t heme_chat_status(uint64_t handle) {
  struct transfer *t = (void *)(uintptr_t)handle;
  long status = 0;
  curl_easy_getinfo(t->easy, CURLINFO_RESPONSE_CODE, &status);
  return (int32_t)status;
}

uint64_t heme_chat_error(uint64_t handle, unsigned char *buf, size_t cap) {
  struct transfer *t = (void *)(uintptr_t)handle;
  if (t->error_len > cap) return 0;
  memcpy(buf, t->error, t->error_len);
  return t->error_len;
}

int32_t heme_chat_cancelled(uint64_t handle) {
  struct transfer *t = (void *)(uintptr_t)handle;
  if (t->cancel < 0) return 0;
  struct pollfd fd = { t->cancel, POLLIN, 0 };
  int result;
  do {
    result = poll(&fd, 1, 0);
  } while (result < 0 && errno == EINTR);
  if (!result) return 0;
  return (fd.revents & (POLLIN | POLLHUP)) ? -2 : -1;
}

// 0 EOF, -1 transport, -2 interrupted, -3 timeout, -4 content type,
// -(1000 + status) HTTP failure. Error bytes are separate from SSE.
int32_t heme_chat_read(uint64_t handle, unsigned char *buf, size_t capacity) {
  struct transfer *t = (void *)(uintptr_t)handle;
  if (!t->attached) {
    if (curl_easy_setopt(t->easy, CURLOPT_HTTPHEADER, t->headers) != CURLE_OK ||
        curl_multi_add_handle(t->multi, t->easy) != CURLM_OK) return -1;
    t->attached = 1;
  }
  for (;;) {
    int cancelled = heme_chat_cancelled(handle);
    if (cancelled) return cancelled;
    if (t->paused) {
      t->paused = 0;
      if (curl_easy_pause(t->easy, CURLPAUSE_CONT) != CURLE_OK) return -1;
    }
    int running;
    if (curl_multi_perform(t->multi, &running) != CURLM_OK) return -1;
    int remaining;
    CURLMsg *msg;
    while ((msg = curl_multi_info_read(t->multi, &remaining))) {
      if (msg->msg == CURLMSG_DONE) {
        t->result = msg->data.result;
        t->ended = 1;
      }
    }
    long status = 0;
    if (curl_easy_getinfo(t->easy, CURLINFO_RESPONSE_CODE, &status) != CURLE_OK) return -1;
    if (status >= 300 && (t->used || t->ended)) return (int32_t)(-1000 - status);
    if (t->used) {
      char *type = NULL;
      if (curl_easy_getinfo(t->easy, CURLINFO_CONTENT_TYPE, &type) != CURLE_OK ||
          !type || !curl_strnequal(type, "text/event-stream", 17) ||
          (type[17] && type[17] != ';' && type[17] != ' ')) return -4;
      size_t n = t->used;
      if (n > capacity || status < 200) return -1;
      memcpy(buf, t->bytes, n);
      t->used = 0;
      return (int32_t)n;
    }
    if (t->ended && t->result == CURLE_PEER_FAILED_VERIFICATION) return -5;
    if (t->ended) return t->result == CURLE_OK ? 0 : t->result == CURLE_OPERATION_TIMEDOUT ? -3 : -1;
    struct curl_waitfd wait = { t->cancel, CURL_WAIT_POLLIN, 0 };
    if (curl_multi_poll(t->multi, &wait, t->cancel >= 0 ? 1 : 0, 1000, NULL) != CURLM_OK) return -1;
  }
}
