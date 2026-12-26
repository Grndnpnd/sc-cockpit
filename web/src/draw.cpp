// Hands LVGL's drawing jobs to the browser, which draws them as shapes and real letters at the screen's own resolution.
#include <Arduino.h>
#include <lvgl.h>
#include "src/draw/lv_draw_label_private.h"
#include "src/draw/lv_draw_private.h"

#include "page.h"
#include "widgets.h"

int g_pictures;
static uint32_t s_letter;

// The fonts in panel/src/assets are compiled with this in place of LVGL's own: it remembers which letter was asked for.
extern "C" bool web_glyph(const lv_font_t *font, lv_font_glyph_dsc_t *g, uint32_t letter, uint32_t next) {
  s_letter = letter;
  return lv_font_get_glyph_dsc_fmt_txt(font, g, letter, next);
}

static uint32_t paint(lv_color_t c, lv_opa_t opa) { return (uint32_t)c.red << 24 | c.green << 16 | c.blue << 8 | opa; }

static int fontNumber(const lv_font_t *f) {
  const lv_font_t *all[] = {&ox14, &ox16, &ox20, &ox30, &ox84, &ic20, &ic34};
  for (int i = 0; i < 7; i++) if (all[i] == f) return i;
  return 0;
}

static void onLetter(lv_draw_task_t *, lv_draw_glyph_dsc_t *d, lv_draw_fill_dsc_t *, const lv_area_t *) {
  if (!d || !d->g || !d->g->resolved_font) return;
  js_letter(fontNumber(d->g->resolved_font), s_letter, d->letter_coords->x1 - d->g->ofs_x,
            d->letter_coords->y1 + d->g->box_h + d->g->ofs_y, paint(d->color, d->opa));
}

static void draw(lv_draw_task_t *t) {
  const lv_area_t &a = t->area, &c = t->clip_area;
  float x = a.x1, y = a.y1, w = lv_area_get_width(&a), h = lv_area_get_height(&a);
  js_clip(c.x1, c.y1, lv_area_get_width(&c), lv_area_get_height(&c));
  switch (t->type) {
    case LV_DRAW_TASK_TYPE_FILL: {
      auto *d = (lv_draw_fill_dsc_t *)t->draw_dsc;
      js_fill(x, y, w, h, d->radius, paint(d->color, d->opa));
      break;
    }
    case LV_DRAW_TASK_TYPE_BORDER: {
      auto *d = (lv_draw_border_dsc_t *)t->draw_dsc;
      js_edge(x, y, w, h, d->radius, d->width, d->side, paint(d->color, d->opa));
      break;
    }
    case LV_DRAW_TASK_TYPE_LABEL: {
      auto *d = (lv_draw_label_dsc_t *)t->draw_dsc;
      lv_draw_label_iterate_characters(t, d, &t->area, onLetter);
      break;
    }
    case LV_DRAW_TASK_TYPE_ARC: {
      auto *d = (lv_draw_arc_dsc_t *)t->draw_dsc;
      js_arc(d->center.x, d->center.y, d->radius, d->width, d->start_angle, d->end_angle, d->rounded, paint(d->color, d->opa));
      break;
    }
    case LV_DRAW_TASK_TYPE_LINE: {
      auto *d = (lv_draw_line_dsc_t *)t->draw_dsc;
      if (d->points)
        for (int i = 1; i < d->point_cnt; i++)
          js_line(d->points[i - 1].x, d->points[i - 1].y, d->points[i].x, d->points[i].y, d->width, paint(d->color, d->opa));
      else js_line(d->p1.x, d->p1.y, d->p2.x, d->p2.y, d->width, paint(d->color, d->opa));
      break;
    }
    case LV_DRAW_TASK_TYPE_TRIANGLE: {
      auto *d = (lv_draw_triangle_dsc_t *)t->draw_dsc;
      js_triangle(d->p[0].x, d->p[0].y, d->p[1].x, d->p[1].y, d->p[2].x, d->p[2].y, paint(d->color, d->opa));
      break;
    }
    case LV_DRAW_TASK_TYPE_IMAGE: {
      auto *d = (lv_draw_image_dsc_t *)t->draw_dsc;
      if (lv_image_src_get_type(d->src) != LV_IMAGE_SRC_VARIABLE) break;
      auto *i = (const lv_image_dsc_t *)d->src;
      if (i->header.cf == LV_COLOR_FORMAT_A8) js_image(i->data, i->header.w, i->header.h, g_pictures, x, y, paint(d->recolor, d->opa));
      break;
    }
    default: break;  // nothing else is used on the pages
  }
}

void drawBegin() {
  auto *u = (lv_draw_unit_t *)lv_draw_create_unit(sizeof(lv_draw_unit_t));
  u->name = "BROWSER";
  u->evaluate_cb = [](lv_draw_unit_t *, lv_draw_task_t *t) -> int32_t {
    t->preference_score = 0;
    t->preferred_draw_unit_id = 1;
    return 0;
  };
  u->dispatch_cb = [](lv_draw_unit_t *, lv_layer_t *layer) -> int32_t {
    lv_draw_task_t *t = lv_draw_get_available_task(layer, nullptr, 1);
    if (!t) return LV_DRAW_UNIT_IDLE;
    t->state = LV_DRAW_TASK_STATE_IN_PROGRESS;
    draw(t);
    t->state = LV_DRAW_TASK_STATE_FINISHED;
    lv_draw_dispatch_request();
    return 1;
  };
}
