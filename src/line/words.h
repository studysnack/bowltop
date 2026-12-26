// The words of the status line aquarium: English, as written in line.c, and Korean. The %s and %f have to come in the same order
static const char *const WORDS[][2] = {
    {"%lds", "%ld초"},
    {"%ldm %lds", "%ld분 %ld초"},
    {"%ldm", "%ld분"},
    {"%ldh %ldm", "%ld시간 %ld분"},
    {"command", "명령"},
    {"%.0f%% context left", "context %.0f%% 남음"},
    {"%s done, %s", "%s 끝남, %s"},
    {"%.0f%% of 5-hour limit used", "5시간 한도 %.0f%% 씀"},
    {"%.0f%% of weekly limit used", "주간 한도 %.0f%% 씀"},
    {"%.0f%% of limit used", "한도 %.0f%% 씀"},
    {", back in %s", ", %s 뒤 다시"},
};
