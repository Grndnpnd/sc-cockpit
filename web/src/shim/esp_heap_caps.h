#pragma once
#include <stdlib.h>
#define MALLOC_CAP_SPIRAM 0
inline void *heap_caps_calloc(size_t n, size_t s, int) { return calloc(n, s); }
inline void *heap_caps_malloc(size_t s, int) { return malloc(s); }
