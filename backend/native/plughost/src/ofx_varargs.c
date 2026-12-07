/* The OFX calls declared with C varargs (parameter values and messages). Rust cannot define a variadic
   function on stable, and a fixed signature reads the arguments from the wrong place on some platforms
   (Apple's arm64 passes them on the stack), so these read the arguments here and hand each one to ofx.rs. */

#include <stdarg.h>
#include <stdio.h>

/* ofx.rs: the parameter's kind (0 none, 1 double, 2 int, 3 string; -1 not a parameter) and how many values it has */
extern int fcofx_kind(void *param, int *count);
extern int fcofx_get(void *param, int index, double *number, int *whole, const char **text);
extern int fcofx_set(void *param, int index, double number, int whole, const char *text);
extern void fcofx_note(const char *kind, const char *text);

static int get_values(void *param, double scale, va_list args) {
  int count = 0;
  int kind = fcofx_kind(param, &count);
  if (kind < 0) return 9; /* kOfxStatErrBadHandle */
  for (int i = 0; i < count; i++) {
    if (kind == 1) {
      double *out = va_arg(args, double *);
      double value = 0;
      fcofx_get(param, i, &value, 0, 0);
      if (out) *out = value * scale;
    } else if (kind == 2) {
      int *out = va_arg(args, int *);
      int value = 0;
      fcofx_get(param, i, 0, &value, 0);
      if (out) *out = (int)(value * scale);
    } else if (kind == 3) {
      const char **out = va_arg(args, const char **);
      const char *value = "";
      fcofx_get(param, i, 0, 0, &value);
      if (out) *out = value;
    }
  }
  return 0;
}

static int set_values(void *param, va_list args) {
  int count = 0;
  int kind = fcofx_kind(param, &count);
  if (kind < 0) return 9;
  for (int i = 0; i < count; i++) {
    if (kind == 1) fcofx_set(param, i, va_arg(args, double), 0, 0);
    else if (kind == 2) fcofx_set(param, i, 0, va_arg(args, int), 0);
    else if (kind == 3) fcofx_set(param, i, 0, 0, va_arg(args, const char *));
  }
  return 0;
}

int fcofx_param_get_value(void *param, ...) {
  va_list args;
  va_start(args, param);
  int status = get_values(param, 1.0, args);
  va_end(args);
  return status;
}

/* values do not change over time here, so the value at any time is the value */
int fcofx_param_get_value_at_time(void *param, double time, ...) {
  va_list args;
  va_start(args, time);
  int status = get_values(param, 1.0, args);
  va_end(args);
  return status;
}

int fcofx_param_get_derivative(void *param, double time, ...) {
  va_list args;
  va_start(args, time);
  int status = get_values(param, 0.0, args);
  va_end(args);
  return status;
}

int fcofx_param_get_integral(void *param, double time1, double time2, ...) {
  va_list args;
  va_start(args, time2);
  int status = get_values(param, time2 - time1, args);
  va_end(args);
  return status;
}

int fcofx_param_set_value(void *param, ...) {
  va_list args;
  va_start(args, param);
  int status = set_values(param, args);
  va_end(args);
  return status;
}

int fcofx_param_set_value_at_time(void *param, double time, ...) {
  va_list args;
  va_start(args, time);
  int status = set_values(param, args);
  va_end(args);
  return status;
}

static void note(const char *kind, const char *format, va_list args) {
  char text[2048];
  vsnprintf(text, sizeof text, format ? format : "", args);
  fcofx_note(kind ? kind : "", text);
}

int fcofx_message(void *handle, const char *kind, const char *id, const char *format, ...) {
  (void)handle;
  (void)id;
  va_list args;
  va_start(args, format);
  note(kind, format, args);
  va_end(args);
  return 0;
}

int fcofx_persistent_message(void *handle, const char *kind, const char *id, const char *format, ...) {
  (void)handle;
  (void)id;
  va_list args;
  va_start(args, format);
  note(kind, format, args);
  va_end(args);
  return 0;
}
