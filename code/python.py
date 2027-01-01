# -*- coding: utf-8 -*-
from typing import Any, List
from java.lang import Float as JFloat, Boolean as JBoolean, Integer as JInteger
from java import jfloat, jarray, dynamic_proxy
from base_plugin import BasePlugin, MethodHook
from hook_utils import find_class
from ui.settings import Switch, Header, Selector, Input, Text, Divider, Custom, SimpleSettingFactory
from ui.bulletin import BulletinHelper
from client_utils import get_last_fragment
from android_utils import run_on_ui_thread
import time

__id__ = "search_bar_control"
__name__ = "Search Bar Control"
__description__ = "Pins the search bar on the main page and helps collapse stories."
__author__ = "@itNotMax - @MaxExteraPlugins"
__version__ = "4.1.19"
__icon__ = "MaxExteraPluginsStickers/3"
__min_version__ = "13.1.1"
__app_version__ = ">=12.5.1"
__sdk_version__ = ">=1.4.3.3"
min_version = "12.5.1"
app_version = ">=12.5.1"
sdk_version = ">=1.4.3.3"


def is_ru_locale() -> bool:
    try:
        from org.telegram.messenger import LocaleController
        lang = str(LocaleController.getInstance().getCurrentLocale().getLanguage() or "").lower()
        if lang:
            return lang in ("ru", "be", "uk", "kk")
    except Exception:
        pass
    try:
        from java.util import Locale
        lang = str(Locale.getDefault().getLanguage() or "").lower()
        return lang in ("ru", "be", "uk", "kk")
    except Exception:
        pass
    return False


def format_argb_hex(color_int: int) -> str:
    c = int(color_int) & 0xFFFFFFFF
    a = (c >> 24) & 0xFF
    r = (c >> 16) & 0xFF
    g = (c >> 8) & 0xFF
    b = c & 0xFF
    if a == 0xFF:
        return f"#{r:02X}{g:02X}{b:02X}"
    return f"#{r:02X}{g:02X}{b:02X}{a:02X}"


def to_signed32(v):
    v = v & 0xFFFFFFFF
    if v >= 0x80000000:
        return v - 0x100000000
    return v


def parse_color(hex_str):
    if not hex_str:
        return None
    s = hex_str.strip().lstrip("#")
    try:
        if len(s) == 6:
            r = int(s[0:2], 16)
            g = int(s[2:4], 16)
            b = int(s[4:6], 16)
            return to_signed32((0xFF << 24) | (r << 16) | (g << 8) | b)
        elif len(s) == 8:
            r = int(s[0:2], 16)
            g = int(s[2:4], 16)
            b = int(s[4:6], 16)
            a = int(s[6:8], 16)
            return to_signed32((a << 24) | (r << 16) | (g << 8) | b)
        else:
            return None
    except Exception:
        return None


def unsigned(c):
    if c is None:
        return 0
    return c if c >= 0 else c + 0x100000000


# ============================================================
# Material Design 3 (M3 / Material You) Python UI Helpers
# Pure Python bit-shifting (Chaquopy-safe: no Color.red/rgb)
# ============================================================

def _to_jint(c):
    c = int(c) & 0xFFFFFFFF
    return c - 0x100000000 if c >= 0x80000000 else c


def _m3_dp(val):
    try:
        from org.telegram.messenger import AndroidUtilities
        return int(AndroidUtilities.dp(jfloat(float(val))))
    except Exception:
        return int(round(float(val) * 2.75))


def _m3_blend(c1, c2, ratio):
    c1 = int(c1) & 0xFFFFFFFF
    c2 = int(c2) & 0xFFFFFFFF
    inv = 1.0 - float(ratio)
    r1, g1, b1 = (c1 >> 16) & 0xFF, (c1 >> 8) & 0xFF, c1 & 0xFF
    r2, g2, b2 = (c2 >> 16) & 0xFF, (c2 >> 8) & 0xFF, c2 & 0xFF
    r = max(0, min(255, int(r1 * inv + r2 * ratio)))
    g = max(0, min(255, int(g1 * inv + g2 * ratio)))
    b = max(0, min(255, int(b1 * inv + b2 * ratio)))
    return 0xFF000000 | (r << 16) | (g << 8) | b


def _m3_with_alpha(c, alpha_byte):
    return _to_jint((int(c) & 0x00FFFFFF) | ((int(alpha_byte) & 0xFF) << 24))


def _m3_haptic(view):
    try:
        from android.view import HapticFeedbackConstants
        if view is not None:
            view.performHapticFeedback(HapticFeedbackConstants.KEYBOARD_TAP)
    except Exception:
        pass


def _m3_nav_bottom():
    try:
        from org.telegram.messenger import AndroidUtilities
        return max(0, int(AndroidUtilities.navigationBarHeight))
    except Exception:
        return 0


class _M3Palette:
    @staticmethod
    def _sys_color(ctx, name, fallback):
        try:
            from android.os import Build
            if ctx is not None and int(Build.VERSION.SDK_INT) >= 31:
                res_id = ctx.getResources().getIdentifier(name, "color", "android")
                if res_id != 0:
                    return int(ctx.getColor(res_id)) & 0xFFFFFFFF
        except Exception:
            pass
        return fallback

    @classmethod
    def resolve(cls, ctx=None):
        is_dark = False
        try:
            from org.telegram.ui.ActionBar import Theme
            is_dark = bool(Theme.isCurrentThemeDark())
        except Exception:
            pass
        if ctx is None:
            try:
                from org.telegram.messenger import ApplicationLoader
                ctx = ApplicationLoader.applicationContext
            except Exception:
                ctx = None
        return cls(ctx, is_dark)

    def __init__(self, ctx, is_dark):
        self.dark = is_dark
        sc = self._sys_color
        if is_dark:
            n900 = sc(ctx, "system_neutral1_900", 0xFF191C20)
            n800 = sc(ctx, "system_neutral1_800", 0xFF2E3135)
            n1000 = sc(ctx, "system_neutral1_1000", 0xFF0C0E12)
            n100 = sc(ctx, "system_neutral1_100", 0xFFE2E2E9)
            nv200 = sc(ctx, "system_neutral2_200", 0xFFC4C6D0)
            nv400 = sc(ctx, "system_neutral2_400", 0xFF8E9099)
            nv700 = sc(ctx, "system_neutral2_700", 0xFF44474F)

            self.surface = _to_jint(_m3_blend(n900, n1000, 0.55))
            self.surface_container_low = _to_jint(_m3_blend(n900, n1000, 0.25))
            self.surface_container = _to_jint(n900)
            self.surface_container_high = _to_jint(_m3_blend(n900, n800, 0.45))
            self.surface_container_highest = _to_jint(_m3_blend(n900, n800, 0.85))

            self.primary = _to_jint(sc(ctx, "system_accent1_200", 0xFFB0C6FF))
            self.on_primary = _to_jint(sc(ctx, "system_accent1_800", 0xFF002D6E))
            self.primary_container = _to_jint(sc(ctx, "system_accent1_700", 0xFF28437F))
            self.on_primary_container = _to_jint(sc(ctx, "system_accent1_100", 0xFFD9E2FF))

            self.secondary_container = _to_jint(sc(ctx, "system_accent2_700", 0xFF3E4759))
            self.on_secondary_container = _to_jint(sc(ctx, "system_accent2_100", 0xFFDAE2F9))

            self.error_container = _to_jint(0xFF5C1A1B)
            self.on_error_container = _to_jint(0xFFFFDAD6)

            self.on_surface = _to_jint(n100)
            self.on_surface_variant = _to_jint(nv200)
            self.outline = _to_jint(nv400)
            self.outline_variant = _to_jint(nv700)
        else:
            n10 = sc(ctx, "system_neutral1_10", 0xFFFBFBFF)
            n50 = sc(ctx, "system_neutral1_50", 0xFFF0F1F8)
            n100 = sc(ctx, "system_neutral1_100", 0xFFE3E5EE)
            n900 = sc(ctx, "system_neutral1_900", 0xFF1A1B20)
            nv700 = sc(ctx, "system_neutral2_700", 0xFF45464F)
            nv500 = sc(ctx, "system_neutral2_500", 0xFF757780)
            nv200 = sc(ctx, "system_neutral2_200", 0xFFC5C6D0)

            self.surface = _to_jint(_m3_blend(n10, n50, 0.25))
            self.surface_container_low = _to_jint(_m3_blend(n10, n50, 0.55))
            self.surface_container = _to_jint(n50)
            self.surface_container_high = _to_jint(_m3_blend(n50, n100, 0.50))
            self.surface_container_highest = _to_jint(n100)

            self.primary = _to_jint(sc(ctx, "system_accent1_600", 0xFF3E5AA9))
            self.on_primary = _to_jint(0xFFFDFDFF)
            self.primary_container = _to_jint(sc(ctx, "system_accent1_100", 0xFFD9E2FF))
            self.on_primary_container = _to_jint(sc(ctx, "system_accent1_900", 0xFF001945))

            self.secondary_container = _to_jint(sc(ctx, "system_accent2_100", 0xFFDAE2F9))
            self.on_secondary_container = _to_jint(sc(ctx, "system_accent2_900", 0xFF131C2B))

            self.error_container = _to_jint(0xFFFCE4E4)
            self.on_error_container = _to_jint(0xFF8C1D18)

            self.on_surface = _to_jint(n900)
            self.on_surface_variant = _to_jint(nv700)
            self.outline = _to_jint(nv500)
            self.outline_variant = _to_jint(nv200)


def _m3_shape(bg_color, top_r_dp, bot_r_dp, stroke_color=0):
    from android.graphics.drawable import GradientDrawable
    gd = GradientDrawable()
    gd.setColor(_to_jint(bg_color))
    t_r = float(_m3_dp(top_r_dp))
    b_r = float(_m3_dp(bot_r_dp))
    if top_r_dp == bot_r_dp:
        gd.setCornerRadius(jfloat(t_r))
    else:
        gd.setCornerRadii(jarray(jfloat)([t_r, t_r, t_r, t_r, b_r, b_r, b_r, b_r]))
    if stroke_color:
        gd.setStroke(max(1, _m3_dp(1)), _to_jint(stroke_color))
    return gd


def _m3_ripple(bg_color, ripple_color, top_r_dp, bot_r_dp, stroke_color=0):
    from android.graphics.drawable import GradientDrawable, RippleDrawable
    from android.content.res import ColorStateList
    t_r = float(_m3_dp(top_r_dp))
    b_r = float(_m3_dp(bot_r_dp))

    content = _m3_shape(bg_color, top_r_dp, bot_r_dp, stroke_color)

    mask = GradientDrawable()
    mask.setColor(_to_jint(0xFFFFFFFF))
    if top_r_dp == bot_r_dp:
        mask.setCornerRadius(jfloat(t_r))
    else:
        mask.setCornerRadii(jarray(jfloat)([t_r, t_r, t_r, t_r, b_r, b_r, b_r, b_r]))

    return RippleDrawable(ColorStateList.valueOf(_to_jint(ripple_color)), content, mask)


def _m3_make_click(fn):
    from android.view import View as _V

    class _ClickProxy(dynamic_proxy(_V.OnClickListener)):
        def __init__(self, cb):
            super().__init__()
            self._cb = cb

        def onClick(self, v):
            _m3_haptic(v)
            try:
                self._cb(v)
            except Exception:
                pass

    return _ClickProxy(fn)


def _m3_pill_button(ctx, label, bg_color, fg_color, ripple_color, stroke_color=0, pad_h_dp=18, pad_v_dp=11, text_sp=14.0, on_click=None):
    from android.widget import TextView
    from android.view import Gravity
    from org.telegram.messenger import AndroidUtilities

    btn = TextView(ctx)
    btn.setText(str(label))
    btn.setAllCaps(False)
    btn.setTextSize(1, jfloat(float(text_sp)))
    btn.setTypeface(AndroidUtilities.bold())
    btn.setTextColor(_to_jint(fg_color))
    btn.setGravity(Gravity.CENTER)
    btn.setSingleLine(True)
    btn.setElevation(jfloat(0.0))
    btn.setPadding(_m3_dp(pad_h_dp), _m3_dp(pad_v_dp), _m3_dp(pad_h_dp), _m3_dp(pad_v_dp))
    btn.setBackground(_m3_ripple(bg_color, ripple_color, 999, 999, stroke_color))
    btn.setClickable(True)
    btn.setFocusable(True)
    if on_click is not None:
        listener = _m3_make_click(on_click)
        btn.setOnClickListener(listener)
        btn.setTag(listener)
    return btn


def _m3_input_box(ctx, pal, initial_text="", hint="", input_type=None):
    from android.widget import EditText
    from android.view import Gravity

    et = EditText(ctx)
    et.setText(str(initial_text or ""))
    if hint:
        et.setHint(str(hint))
    et.setTextSize(1, jfloat(15.0))
    et.setTextColor(pal.on_surface)
    et.setHintTextColor(pal.on_surface_variant)
    et.setSingleLine(True)
    et.setGravity(Gravity.CENTER_VERTICAL)
    et.setPadding(_m3_dp(14), _m3_dp(12), _m3_dp(14), _m3_dp(12))
    et.setBackground(_m3_shape(pal.surface_container_highest, 12, 12, pal.outline))
    if input_type is not None:
        try:
            et.setInputType(int(input_type))
        except Exception:
            pass
    try:
        et.setSelection(len(str(initial_text or "")))
    except Exception:
        pass
    return et


class ScrollYHook(MethodHook):

    def __init__(self, plugin):
        self.plugin = plugin
        self._field_cache = {}
        self._method_cache = {}
        self._eligible_cache = {}
        self._expanded_by_user = False
        self._last_instance = None
        self._dp81 = None
        self._expand_time = 0
        self._style_applied = False
        self._custom_style_used = False
        self._search_dp = None
        self._scroll_vertically_depth = 0
        self._hooked_lm_classes = set()
        self._hooked_activities = set()
        self._lm_to_activity = {}
        self._recheck_pending = False
        self._in_force_collapse = False
        self._in_ensure = False

    def _resolve_field(self, instance, name):
        cls_obj = instance.getClass()
        cache_key = (str(cls_obj.getName()), name)
        if cache_key in self._field_cache:
            return self._field_cache[cache_key]
        try:
            cls = cls_obj
            while cls is not None:
                try:
                    f = cls.getDeclaredField(name)
                    f.setAccessible(True)
                    self._field_cache[cache_key] = f
                    return f
                except Exception:
                    cls = cls.getSuperclass()
        except Exception:
            pass
        self._field_cache[cache_key] = None
        return None

    def _resolve_method(self, instance, name, *param_types):
        cls_obj = instance.getClass()
        cache_key = (str(cls_obj.getName()), name, len(param_types))
        if cache_key in self._method_cache:
            return self._method_cache[cache_key]
        try:
            cls = cls_obj
            while cls is not None:
                try:
                    m = cls.getDeclaredMethod(name, *param_types)
                    m.setAccessible(True)
                    self._method_cache[cache_key] = m
                    return m
                except Exception:
                    cls = cls.getSuperclass()
        except Exception:
            pass
        self._method_cache[cache_key] = None
        return None

    def _call_set_scroll_y(self, instance, val):
        try:
            m = self._resolve_method(instance, "setScrollY", JFloat.TYPE)
            if m is not None:
                m.invoke(instance, JFloat(float(val)))
        except Exception:
            pass

    def _call_is_support_search(self, instance):
        try:
            m = self._resolve_method(instance, "isSupportSearch")
            if m is not None:
                return bool(m.invoke(instance))
        except Exception:
            pass
        return True

    def _get_field(self, instance, name):
        f = self._resolve_field(instance, name)
        if f is not None:
            try:
                return f.get(instance)
            except Exception:
                pass
        return None

    def _set_field(self, instance, name, value):
        f = self._resolve_field(instance, name)
        if f is not None:
            try:
                f.set(instance, value)
                return True
            except Exception:
                pass
        return False

    def _get_folder_id(self, instance):
        try:
            from java.lang import System
            ihc = int(System.identityHashCode(instance))
            cached = self._eligible_cache.get(ihc)
            if cached is not None:
                return cached[1]
        except Exception:
            pass
        v = self._get_field(instance, "folderId")
        return int(v) if v is not None else 0

    def _is_eligible_dialogs(self, instance):
        if instance is None:
            return False
        try:
            from java.lang import System
            ihc = int(System.identityHashCode(instance))
            cached = self._eligible_cache.get(ihc)
            if cached is not None:
                return cached[0]
        except Exception:
            ihc = None
        folder_id = self._get_field(instance, "folderId")
        folder_id = int(folder_id) if folder_id is not None else 0
        eligible = True
        if self._get_field(instance, "onlySelect") == True:
            eligible = False
        elif (cid := self._get_field(instance, "communityId")) is not None and int(cid) != 0:
            eligible = False
        elif (dtype := self._get_field(instance, "initialDialogsType")) is not None and int(dtype) != 0:
            eligible = False
        elif self._get_field(instance, "inPreviewMode") == True:
            eligible = False
        elif folder_id not in (0, 1):
            eligible = False
        if ihc is not None:
            if len(self._eligible_cache) > 64:
                self._eligible_cache.clear()
            self._eligible_cache[ihc] = (eligible, folder_id)
        return eligible

    def _should_pin(self, instance):
        if not self._is_eligible_dialogs(instance):
            return False
        mode = self.plugin._pin_mode
        folder_id = self._get_folder_id(instance)
        is_archive = (folder_id == 1)
        if mode == 0 and not is_archive:
            return True
        if mode == 1 and is_archive:
            return True
        if mode == 2:
            return True
        return False

    def _get_dp81(self):
        if self._dp81 is None:
            try:
                from org.telegram.messenger import AndroidUtilities
                self._dp81 = float(int(AndroidUtilities.dp(jfloat(81.0))))
            except Exception:
                self._dp81 = 0.0
        return self._dp81

    def _get_search_dp(self):
        if self._search_dp is None:
            try:
                from org.telegram.messenger import AndroidUtilities
                self._search_dp = int(AndroidUtilities.dp(jfloat(48.0)))
            except Exception:
                self._search_dp = 0
        return self._search_dp

    def _has_any_stories(self, instance):
        if self._get_field(instance, "hasStories") == True:
            return True
        if self._get_field(instance, "animateToHasStories") == True:
            return True
        if self._get_field(instance, "dialogStoriesCellVisible") == True:
            return True
        if not (self._get_field(instance, "hasOnlySlefStories") == False and self._get_field(instance, "hasOnlySelfStories") == False):
            if self._get_field(instance, "hasOnlySlefStories") == True or self._get_field(instance, "hasOnlySelfStories") == True:
                return True
        return False

    def _force_collapsed_stories(self, instance):
        if self._in_force_collapse or not self._has_any_stories(instance):
            return
        self._in_force_collapse = True
        try:
            was_true = (self._get_field(instance, "hasStories") == True)
            self._set_field(instance, "hasStories", False)
            self._set_field(instance, "animateToHasStories", False)
            if not self._set_field(instance, "hasOnlySlefStories", True):
                self._set_field(instance, "hasOnlySelfStories", True)
            self._set_field(instance, "dialogStoriesCellVisible", True)
            cell = self._get_field(instance, "dialogStoriesCell")
            if cell is not None:
                try:
                    cell.setVisibility(0)
                except Exception:
                    pass
            if was_true:
                self._set_field(instance, "scrollAdditionalOffset", jfloat(0.0))
                # Never write scrollYOffset directly via reflection — that makes
                # setScrollY(0) early-return and skips checkUi_searchFieldVisibility().
                self._call_set_scroll_y(instance, 0.0)
                self._ensure_search_visible(instance)
                fv = self._get_field(instance, "fragmentView")
                if fv is not None:
                    try:
                        fv.requestLayout()
                        fv.invalidate()
                    except Exception:
                        pass

                def _snap_after_layout():
                    try:
                        if not self._should_pin(instance):
                            return
                        vps = self._get_field(instance, "viewPages")
                        if vps is None or len(vps) == 0 or vps[0] is None:
                            return
                        vp = vps[0]
                        self._set_field(instance, "scrollAdditionalOffset", jfloat(0.0))
                        self._set_field(vp, "pageAdditionalOffset", jfloat(0.0))
                        lv = self._get_field(vp, "listView")
                        lm = self._get_field(vp, "layoutManager")
                        if lv is not None and lm is not None and lv.getScrollState() == 0:
                            fp = 0
                            try:
                                dt = self._get_field(vp, "dialogsType")
                                ast = self._get_field(vp, "archivePullViewState")
                                if dt == 0 and ast == 2 and instance.hasHiddenArchive():
                                    fp = 1
                            except Exception:
                                pass
                            lm.scrollToPositionWithOffset(fp, 0)
                        self._call_set_scroll_y(instance, 0.0)
                        self._ensure_search_visible(instance)
                    except Exception:
                        pass

                run_on_ui_thread(_snap_after_layout)
        finally:
            self._in_force_collapse = False

    def _restore_stories(self, instance):
        self._set_field(instance, "hasStories", True)
        self._set_field(instance, "animateToHasStories", True)
        if not self._set_field(instance, "hasOnlySlefStories", False):
            self._set_field(instance, "hasOnlySelfStories", False)

    def trigger_expand(self):
        instance = self._last_instance
        if instance is None:
            return
        self._expanded_by_user = True
        self._expand_time = time.time()
        self._restore_stories(instance)
        try:
            cls = instance.getClass()
            while cls is not None:
                try:
                    m = cls.getDeclaredMethod(
                        "scrollToTop", JBoolean.TYPE, JBoolean.TYPE
                    )
                    m.setAccessible(True)
                    m.invoke(instance, True, True)
                    return
                except Exception:
                    cls = cls.getSuperclass()
        except Exception:
            pass

    def apply_style(self, instance):
        try:
            if not self._is_eligible_dialogs(instance):
                return
            search_field = self._get_field(instance, "fragmentSearchField")
            if search_field is None:
                return

            bg_hex = self.plugin.get_setting("panel_bg_color", "")
            text_hex = self.plugin.get_setting("panel_text_color", "")
            icon_hex = self.plugin.get_setting("panel_icon_color", "")
            radius_str = self.plugin.get_setting("panel_radius", "")

            bg_color = parse_color(bg_hex)
            text_color = parse_color(text_hex)
            icon_color = parse_color(icon_hex)

            radius = -1.0
            if radius_str and str(radius_str).strip():
                try:
                    radius = float(str(radius_str).strip())
                except Exception:
                    radius = -1.0

            if bg_color is None and text_color is None and icon_color is None and radius < 0:
                if not self._custom_style_used:
                    return

            from org.telegram.messenger import AndroidUtilities
            from org.telegram.ui.ActionBar import Theme

            if bg_color is not None or radius >= 0:
                self._custom_style_used = True
                try:
                    from android.graphics.drawable import GradientDrawable
                    drawable = GradientDrawable()
                    if bg_color is not None:
                        drawable.setColor(bg_color)
                    else:
                        drawable.setColor(Theme.multAlpha(Theme.getColor(Theme.key_windowBackgroundWhiteBlackText), 0.08))
                    r_dp = radius if radius >= 0 else 24.0
                    drawable.setCornerRadius(float(AndroidUtilities.dp(jfloat(float(r_dp)))))
                    search_field.setBackground(drawable)
                except Exception:
                    pass
            elif self._custom_style_used:
                try:
                    search_field.setBackground(None)
                    if hasattr(search_field, "updateColors"):
                        search_field.updateColors()
                except Exception:
                    pass

            edit_text = None
            try:
                edit_text = search_field.editText
            except Exception:
                pass

            if edit_text is not None:
                try:
                    if text_color is not None:
                        edit_text.setHintTextColor(text_color)
                    else:
                        edit_text.setHintTextColor(Theme.getColor(Theme.key_windowBackgroundWhiteGrayText))
                except Exception:
                    pass

            effective_icon = icon_color if icon_color is not None else text_color
            try:
                from android.graphics import PorterDuff, PorterDuffColorFilter
                cf = PorterDuffColorFilter(effective_icon, PorterDuff.Mode.SRC_IN) if effective_icon is not None else None
                si = self._get_field(search_field, "searchIcon")
                if si is not None:
                    si.setColorFilter(cf)
                ci = self._get_field(search_field, "closeIcon")
                if ci is not None:
                    ci.setColorFilter(cf)
            except Exception:
                pass

        except Exception:
            pass

    def _schedule_search_recheck(self, inst):
        if self._recheck_pending:
            return
        self._recheck_pending = True

        def recheck():
            self._recheck_pending = False
            self._ensure_search_visible(inst)

        run_on_ui_thread(recheck, 240)

    def _hide_search_item(self, inst):
        try:
            if not self._should_pin(inst):
                return
            try:
                from com.exteragram.messenger import ExteraConfig
                if ExteraConfig.getHideDialogsSearchBar():
                    return
            except Exception:
                pass
            if not self._call_is_support_search(inst):
                return
            action_bar = self._get_field(inst, "actionBar")
            if action_bar is not None:
                try:
                    if action_bar.isActionModeShowed():
                        return
                except Exception:
                    pass
            p_am = self._get_field(inst, "progressToActionMode")
            if p_am is not None and float(p_am) > 0.01:
                return
            right_container = self._get_field(inst, "rightSlidingDialogContainer")
            if right_container is not None:
                try:
                    if right_container.hasFragment():
                        return
                except Exception:
                    pass
            if self._get_field(inst, "searchIsShowed") == True:
                return
            anim = self._get_field(inst, "animatorSearchButtonVisible")
            if anim is not None:
                try:
                    anim.setValue(False, False)
                except Exception:
                    pass
            si = self._get_field(inst, "searchItem")
            if si is not None:
                if si.getVisibility() != 8:
                    si.setVisibility(8)
                if float(si.getAlpha()) > 0.0:
                    si.setAlpha(jfloat(0.0))
        except Exception:
            pass

    def _ensure_search_visible(self, inst):
        if self._in_ensure:
            return
        self._in_ensure = True
        try:
            if not self._should_pin(inst):
                return
            search_field = self._get_field(inst, "fragmentSearchField")
            if search_field is None:
                return
            try:
                if not self._call_is_support_search(inst):
                    return
            except Exception:
                pass
            try:
                from com.exteragram.messenger import ExteraConfig
                if ExteraConfig.getHideDialogsSearchBar():
                    return
            except Exception:
                pass
            action_bar = self._get_field(inst, "actionBar")
            if action_bar is not None:
                try:
                    if action_bar.isActionModeShowed():
                        self._schedule_search_recheck(inst)
                        return
                except Exception:
                    pass
            p_am = self._get_field(inst, "progressToActionMode")
            if p_am is not None and float(p_am) > 0.01:
                self._schedule_search_recheck(inst)
                return
            if self._get_field(inst, "searchIsShowed") == True:
                return
            s_prog = self._get_field(inst, "searchAnimationProgress")
            if s_prog is not None and float(s_prog) > 0.01:
                self._schedule_search_recheck(inst)
                return
            right_container = self._get_field(inst, "rightSlidingDialogContainer")
            if right_container is not None:
                try:
                    if right_container.hasFragment():
                        return
                except Exception:
                    pass
            vis_changed = False
            style_changed = False
            if search_field.getVisibility() != 0:
                search_field.setVisibility(0)
                vis_changed = True
            if float(search_field.getAlpha()) < 1.0:
                search_field.setAlpha(jfloat(1.0))
                style_changed = True
            if float(search_field.getScaleX()) < 0.999:
                search_field.setScaleX(jfloat(1.0))
                style_changed = True
            if float(search_field.getScaleY()) < 0.999:
                search_field.setScaleY(jfloat(1.0))
                style_changed = True
            if abs(float(search_field.getTranslationX())) > 0.5:
                search_field.setTranslationX(jfloat(0.0))
                style_changed = True
            try:
                from org.telegram.messenger import AndroidUtilities
                max_ty = float(self._get_search_dp()) * 0.6
                cur_ty = float(search_field.getTranslationY())
                if max_ty > 0 and cur_ty < -max_ty:
                    search_field.setTranslationY(jfloat(-float(AndroidUtilities.dp(jfloat(4.0)))))
                    style_changed = True
            except Exception:
                pass

            collapse = self.plugin._collapse_stories
            is_archive = (self._get_folder_id(inst) == 1)
            has_stories = (self._get_field(inst, "hasStories") == True)
            if collapse and not is_archive and not self._expanded_by_user:
                has_stories = False
            min_y = -self._get_dp81() if has_stories else 0.0
            sy = self._get_field(inst, "scrollYOffset")
            scrolled = False
            if sy is None or float(sy) < min_y:
                self._call_set_scroll_y(inst, min_y)
                scrolled = True
            if vis_changed or style_changed or scrolled:
                if vis_changed:
                    search_field.requestLayout()
                search_field.invalidate()
                fv = self._get_field(inst, "fragmentView")
                if fv is not None:
                    fv.invalidate()
            self._hide_search_item(inst)
        except Exception:
            pass
        finally:
            self._in_ensure = False

    def _get_activity_for_lm(self, lm):
        try:
            from java.lang import System
            ref = self._lm_to_activity.get(int(System.identityHashCode(lm)))
            if ref is not None:
                inst = ref()
                if inst is not None:
                    return inst
        except Exception:
            pass
        return self._last_instance

    def _ensure_lm_hooked(self, instance):
        try:
            from java.lang import System
            from java.lang.ref import WeakReference
            view_pages = self._get_field(instance, "viewPages")
            if view_pages is None:
                return
            hooked_any = False
            for page in view_pages:
                if page is None:
                    continue
                lm = self._get_field(page, "layoutManager")
                if lm is None:
                    continue
                hooked_any = True
                self._lm_to_activity[int(System.identityHashCode(lm))] = WeakReference(instance).get
                cls_obj = lm.getClass()
                cls_name = str(cls_obj.getName())
                if cls_name not in self._hooked_lm_classes:
                    self._hooked_lm_classes.add(cls_name)
                    self.plugin.hook_all_methods(cls_obj, "scrollVerticallyBy", ScrollVerticallyByHook(self))
                    self.plugin.hook_all_methods(cls_obj, "scrollToPositionWithOffset", ScrollToPositionWithOffsetHook(self))
            if hooked_any:
                if len(self._hooked_activities) > 64:
                    self._hooked_activities.clear()
                self._hooked_activities.add(int(System.identityHashCode(instance)))
        except Exception:
            pass

    def before_hooked_method(self, param):
        try:
            value = param.args[0]
            if value is None:
                return

            fval = float(value)
            if not self._is_eligible_dialogs(param.thisObject):
                return
            if self._last_instance is not None and not self._last_instance.equals(param.thisObject):
                self._expanded_by_user = False
                self._style_applied = False
            self._last_instance = param.thisObject

            try:
                from java.lang import System
                if int(System.identityHashCode(param.thisObject)) not in self._hooked_activities:
                    self._ensure_lm_hooked(param.thisObject)
            except Exception:
                pass

            should_pin = self._should_pin(param.thisObject)
            collapse = self.plugin._collapse_stories

            folder_id = self._get_folder_id(param.thisObject)
            is_archive = (folder_id == 1)

            if collapse and not is_archive:
                if self._expanded_by_user:
                    dp81 = self._get_dp81()
                    elapsed = time.time() - self._expand_time
                    if dp81 > 0 and fval <= -dp81 and elapsed > 0.6:
                        self._expanded_by_user = False
                        self._force_collapsed_stories(param.thisObject)
                        new_val = fval + dp81
                        if should_pin and new_val < 0:
                            new_val = 0.0
                        param.args[0] = JFloat(float(new_val))
                    return
                self._force_collapsed_stories(param.thisObject)

            if should_pin:
                has_stories = (self._get_field(param.thisObject, "hasStories") == True)
                if collapse and not is_archive and not self._expanded_by_user:
                    has_stories = False
                min_scroll_y = -self._get_dp81() if has_stories else 0.0
                if fval < min_scroll_y:
                    param.args[0] = JFloat(float(min_scroll_y))
        except Exception:
            pass

    def after_hooked_method(self, param):
        inst = param.thisObject
        if not self._style_applied:
            self._style_applied = True
            try:
                self.apply_style(inst)
            except Exception:
                self._style_applied = False
        if self._in_ensure or self._in_force_collapse:
            return
        try:
            if not self._should_pin(inst):
                return
            sf = self._get_field(inst, "fragmentSearchField")
            si = self._get_field(inst, "searchItem")
            sf_bad = (sf is not None and (sf.getVisibility() != 0 or float(sf.getAlpha()) < 0.99))
            si_bad = (si is not None and si.getVisibility() == 0 and float(si.getAlpha()) > 0.01)
            if sf_bad or si_bad:
                self._ensure_search_visible(inst)
        except Exception:
            pass


class GetMaxScrollYOffsetHook(MethodHook):

    def __init__(self, scroll_y_hook):
        self.syh = scroll_y_hook

    def after_hooked_method(self, param):
        try:
            self.syh._last_instance = param.thisObject
            if not self.syh._should_pin(param.thisObject):
                return
            collapse = self.syh.plugin._collapse_stories
            is_archive = (self.syh._get_folder_id(param.thisObject) == 1)
            has_stories = (self.syh._get_field(param.thisObject, "hasStories") == True)
            if collapse and not is_archive and not self.syh._expanded_by_user:
                has_stories = False
            max_scroll_y = int(self.syh._get_dp81()) if has_stories else 0
            param.setResult(JInteger(max_scroll_y))
        except Exception:
            pass


class GetSearchFieldHeightHook(MethodHook):

    def __init__(self, scroll_y_hook):
        self.syh = scroll_y_hook

    def before_hooked_method(self, param):
        if self.syh._scroll_vertically_depth > 0:
            param.setResult(JInteger(0))


class ScrollVerticallyByHook(MethodHook):

    def __init__(self, scroll_y_hook):
        self.syh = scroll_y_hook
        self._stack = []

    def before_hooked_method(self, param):
        pushed = False
        try:
            if len(param.args) > 0 and int(param.args[0]) < 0:
                inst = self.syh._get_activity_for_lm(param.thisObject)
                if inst is not None and self.syh._should_pin(inst):
                    self.syh._scroll_vertically_depth += 1
                    pushed = True
        except Exception:
            pass
        self._stack.append(pushed)

    def after_hooked_method(self, param):
        try:
            if self._stack and self._stack.pop():
                if self.syh._scroll_vertically_depth > 0:
                    self.syh._scroll_vertically_depth -= 1
        except Exception:
            pass


class ScrollToPositionWithOffsetHook(MethodHook):

    def __init__(self, scroll_y_hook):
        self.syh = scroll_y_hook

    def before_hooked_method(self, param):
        try:
            if len(param.args) < 2:
                return
            inst = self.syh._get_activity_for_lm(param.thisObject)
            if inst is None or not self.syh._should_pin(inst):
                return
            if self.syh._get_field(param.thisObject, "fixOffset") == True:
                return

            pos = int(param.args[0])
            offset = int(param.args[1])

            view_pages = self.syh._get_field(inst, "viewPages")
            if view_pages is None or len(view_pages) == 0 or view_pages[0] is None:
                return
            vp = view_pages[0]
            lm = self.syh._get_field(vp, "layoutManager")
            if lm is None or not lm.equals(param.thisObject):
                return
            list_view = self.syh._get_field(vp, "listView")
            if list_view is None:
                return

            first_pos = 0
            try:
                dialogs_type = self.syh._get_field(vp, "dialogsType")
                archive_state = self.syh._get_field(vp, "archivePullViewState")
                if dialogs_type == 0 and archive_state == 2 and inst.hasHiddenArchive():
                    first_pos = 1
            except Exception:
                pass

            if pos != first_pos:
                return

            collapse = self.syh.plugin._collapse_stories
            is_archive = (self.syh._get_folder_id(inst) == 1)
            has_stories = (self.syh._get_field(inst, "hasStories") == True)
            if collapse and not is_archive and not self.syh._expanded_by_user:
                has_stories = False

            stories_h = int(self.syh._get_dp81()) if has_stories else 0
            min_offset = -stories_h
            if offset >= min_offset:
                return

            p_top = int(list_view.getPaddingTop())
            target_top = p_top - stories_h
            search_h = self.syh._get_search_dp()
            holder = list_view.findViewHolderForAdapterPosition(first_pos)
            if holder is None or int(holder.itemView.getTop()) >= target_top - search_h - 4:
                param.args[1] = JInteger(min_offset)
        except Exception:
            pass


class CheckSearchVisibilityHook(MethodHook):

    def __init__(self, scroll_y_hook):
        self.syh = scroll_y_hook

    def after_hooked_method(self, param):
        self.syh._ensure_search_visible(param.thisObject)


class CheckItemSearchVisibilityHook(MethodHook):

    def __init__(self, scroll_y_hook):
        self.syh = scroll_y_hook

    def after_hooked_method(self, param):
        self.syh._hide_search_item(param.thisObject)


class OnBecomeVisibleHook(MethodHook):

    def __init__(self, scroll_y_hook, on_resume_hook):
        self.syh = scroll_y_hook
        self.orh = on_resume_hook

    def after_hooked_method(self, param):
        try:
            inst = param.thisObject
            self.syh._last_instance = inst
            self.syh._ensure_lm_hooked(inst)
            self.syh._ensure_search_visible(inst)
            self.syh.plugin._restore_top_chat(inst, self.orh)
        except Exception:
            pass


class CreateViewHook(MethodHook):

    def __init__(self, scroll_y_hook):
        self.syh = scroll_y_hook

    def after_hooked_method(self, param):
        inst = param.thisObject
        self.syh._last_instance = inst
        self.syh._ensure_lm_hooked(inst)

        def sync_after_create():
            try:
                if self.syh._last_instance is not None and not self.syh._last_instance.equals(inst):
                    return
                self.syh._ensure_lm_hooked(inst)
                self.syh._ensure_search_visible(inst)
                self.syh.apply_style(inst)
                orh = getattr(self.syh.plugin, "_on_resume_hook", None)
                if orh is not None:
                    self.syh.plugin._restore_top_chat(inst, orh)
            except Exception:
                pass

        sync_after_create()
        run_on_ui_thread(sync_after_create, 150)
        run_on_ui_thread(sync_after_create, 500)
        run_on_ui_thread(sync_after_create, 1200)


class UpdateHasStoriesHook(MethodHook):

    def __init__(self, scroll_y_hook):
        self.syh = scroll_y_hook

    def after_hooked_method(self, param):
        try:
            inst = param.thisObject
            self.syh._last_instance = inst
            if not self.syh._should_pin(inst):
                return
            collapse = self.syh.plugin._collapse_stories
            is_archive = (self.syh._get_folder_id(inst) == 1)
            if collapse and not is_archive and not self.syh._expanded_by_user:
                self.syh._force_collapsed_stories(inst)
                self.syh._set_field(inst, "scrollAdditionalOffset", jfloat(0.0))
            self.syh._ensure_search_visible(inst)
            orh = getattr(self.syh.plugin, "_on_resume_hook", None)
            if orh is not None:
                self.syh.plugin._restore_top_chat(inst, orh)
        except Exception:
            pass


class OnTransitionEndHook(MethodHook):

    def __init__(self, scroll_y_hook, on_resume_hook):
        self.syh = scroll_y_hook
        self.orh = on_resume_hook

    def after_hooked_method(self, param):
        inst = param.thisObject
        self.syh._last_instance = inst
        self.syh._ensure_search_visible(inst)
        try:
            is_open = bool(param.args[0]) if len(param.args) > 0 else False
            if is_open and self.syh._should_pin(inst):
                info = self.orh._get_top_info(inst)
                if info is not None:
                    _, lv, lm, fp, toff, ttop = info
                    if lv.getScrollState() == 0:
                        holder = lv.findViewHolderForAdapterPosition(fp)
                        search_h = self.syh._get_search_dp()
                        if holder is not None and (ttop - search_h - 4) <= int(holder.itemView.getTop()) < ttop - 2:
                            lm.scrollToPositionWithOffset(fp, toff)
                            self.syh._call_set_scroll_y(inst, toff)
        except Exception:
            pass


class OnResumeHook(MethodHook):

    def __init__(self, scroll_y_hook):
        self.syh = scroll_y_hook
        self._was_at_top = False

    def _get_top_info(self, inst):
        view_pages = self.syh._get_field(inst, "viewPages")
        if view_pages is None or len(view_pages) == 0 or view_pages[0] is None:
            return None
        vp = view_pages[0]
        list_view = self.syh._get_field(vp, "listView")
        lm = self.syh._get_field(vp, "layoutManager")
        if list_view is None or lm is None:
            return None

        first_pos = 0
        try:
            dialogs_type = self.syh._get_field(vp, "dialogsType")
            archive_state = self.syh._get_field(vp, "archivePullViewState")
            if dialogs_type == 0 and archive_state == 2 and inst.hasHiddenArchive():
                first_pos = 1
        except Exception:
            pass

        collapse = self.syh.plugin._collapse_stories
        is_archive = (self.syh._get_folder_id(inst) == 1)
        has_stories = (self.syh._get_field(inst, "hasStories") == True)
        if collapse and not is_archive and not self.syh._expanded_by_user:
            has_stories = False

        stories_h = int(self.syh._get_dp81()) if has_stories else 0
        target_offset = -stories_h
        p_top = int(list_view.getPaddingTop())
        target_top = p_top - stories_h
        return vp, list_view, lm, first_pos, target_offset, target_top

    def before_hooked_method(self, param):
        self._was_at_top = False
        try:
            inst = param.thisObject
            self.syh._last_instance = inst
            self.syh._ensure_lm_hooked(inst)
            if not self.syh._should_pin(inst):
                return
            collapse = self.syh.plugin._collapse_stories
            is_archive = (self.syh._get_folder_id(inst) == 1)
            if collapse and not is_archive and not self.syh._expanded_by_user:
                self.syh._force_collapsed_stories(inst)
                self.syh._set_field(inst, "scrollAdditionalOffset", jfloat(0.0))
                sy = self.syh._get_field(inst, "scrollYOffset")
                if sy is not None and float(sy) < 0.0:
                    self.syh._call_set_scroll_y(inst, 0.0)
            else:
                has_stories = (self.syh._get_field(inst, "hasStories") == True)
                min_y = -self.syh._get_dp81() if has_stories else 0.0
                sy = self.syh._get_field(inst, "scrollYOffset")
                if sy is not None and float(sy) < min_y:
                    self.syh._call_set_scroll_y(inst, float(min_y))

            info = self._get_top_info(inst)
            if info is not None:
                vp, list_view, lm, first_pos, target_offset, target_top = info
                holder = list_view.findViewHolderForAdapterPosition(first_pos)
                if holder is None or int(holder.itemView.getTop()) >= target_top - 4:
                    self._was_at_top = True
        except Exception:
            pass

    def after_hooked_method(self, param):
        try:
            self.syh._ensure_search_visible(param.thisObject)
        except Exception:
            pass
        if not self._was_at_top:
            return
        self._was_at_top = False
        try:
            inst = param.thisObject
            info = self._get_top_info(inst)
            if info is None:
                return
            vp, list_view, lm, first_pos, target_offset, target_top = info

            def restore_top():
                try:
                    if not self.syh._should_pin(inst):
                        return
                    if list_view.getScrollState() != 0:
                        return
                    info2 = self._get_top_info(inst)
                    if info2 is None:
                        return
                    _, lv2, lm2, fp2, toff2, ttop2 = info2
                    holder = lv2.findViewHolderForAdapterPosition(fp2)
                    if holder is not None and int(holder.itemView.getTop()) < ttop2:
                        lm2.scrollToPositionWithOffset(fp2, toff2)
                        self.syh._call_set_scroll_y(inst, toff2)
                except Exception:
                    pass

            run_on_ui_thread(restore_top)
            run_on_ui_thread(restore_top, 250)
        except Exception:
            pass


class ShowSearchHook(MethodHook):

    def __init__(self, scroll_y_hook, on_resume_hook):
        self.syh = scroll_y_hook
        self.orh = on_resume_hook
        self._was_at_top = False

    def before_hooked_method(self, param):
        try:
            inst = param.thisObject
            self.syh._last_instance = inst
            if not self.syh._should_pin(inst):
                return
            show = bool(param.args[0]) if len(param.args) > 0 else False
            if show:
                self._was_at_top = False
                info = self.orh._get_top_info(inst)
                if info is not None:
                    _, list_view, _, first_pos, _, target_top = info
                    holder = list_view.findViewHolderForAdapterPosition(first_pos)
                    if holder is not None and int(holder.itemView.getTop()) >= target_top - 4:
                        self._was_at_top = True
        except Exception:
            pass

    def after_hooked_method(self, param):
        try:
            inst = param.thisObject
            if not self.syh._should_pin(inst):
                return
            show = bool(param.args[0]) if len(param.args) > 0 else False
            if not show and self._was_at_top:
                self._was_at_top = False

                def restore_top():
                    try:
                        if not self.syh._should_pin(inst):
                            return
                        info = self.orh._get_top_info(inst)
                        if info is None:
                            return
                        _, lv, lm, fp, toff, ttop = info
                        if lv.getScrollState() != 0:
                            return
                        holder = lv.findViewHolderForAdapterPosition(fp)
                        if holder is not None and int(holder.itemView.getTop()) < ttop:
                            lm.scrollToPositionWithOffset(fp, toff)
                            self.syh._call_set_scroll_y(inst, toff)
                        self.syh._ensure_search_visible(inst)
                    except Exception:
                        pass

                run_on_ui_thread(restore_top)
                run_on_ui_thread(restore_top, 220)
        except Exception:
            pass


class ScrollToTopHook(MethodHook):

    def __init__(self, scroll_y_hook):
        self.syh = scroll_y_hook

    def before_hooked_method(self, param):
        try:
            if len(param.args) >= 2 and bool(param.args[1]):
                collapse = self.syh.plugin._collapse_stories
                folder_id = self.syh._get_folder_id(param.thisObject)
                if collapse and folder_id != 1 and not self.syh._expanded_by_user:
                    self.syh._expanded_by_user = True
                    self.syh._expand_time = time.time()
                    self.syh._restore_stories(param.thisObject)
        except Exception:
            pass


class OpenSelfStoriesHook(MethodHook):

    def __init__(self, scroll_y_hook):
        self.syh = scroll_y_hook

    def before_hooked_method(self, param):
        try:
            collapse = self.syh.plugin._collapse_stories
            if not collapse:
                return
            instance = self.syh._last_instance
            if instance is not None:
                folder_id = self.syh._get_folder_id(instance)
                if folder_id == 1:
                    return
            if not self.syh._expanded_by_user:
                param.setResult(None)
                self.syh.trigger_expand()
        except Exception:
            pass



# ============================================================
# MaxExteraPlugins Shared Author & Channel Subscription Module
# ============================================================
class AuthorChannelHelper:
    GLOBAL_PREFS_NAME = "max_extera_plugins_global"
    HINT_TAG = "mep_sub_hint_cell"

    DEFAULT_LINKS = {
        "channel_username": "MaxExteraPlugins",
        "channel_url": "https://t.me/MaxExteraPlugins",
        "header": {"ru": "MaxExteraPlugins", "en": "MaxExteraPlugins"},
        "buttons": [
            {"title": {"ru": "Канал автора", "en": "Author's Channel"}, "icon": "msg_channel", "url": "https://t.me/MaxExteraPlugins"},
            {"title": {"ru": "Сообщить о баге", "en": "Report a bug"}, "icon": "msg_help", "url": "https://t.me/MaxExteraBot"},
            {"title": {"ru": "Исходный код", "en": "Source code"}, "icon": "msg_link", "url": "https://github.com/MaxExteraPlugins/search_bar_control"}
        ]
    }

    _TEXTS = {
        "hint_title": {"ru": "MaxExteraPlugins", "en": "MaxExteraPlugins"},
        "hint_subtitle": {
            "ru": "Вы используете наши плагины — будем рады подписке!",
            "en": "You use our plugins — we'd appreciate your subscription!"
        },
        "settings_channel": {"ru": "Канал автора", "en": "Author's Channel"},
        "settings_bug_report": {"ru": "Сообщить о баге", "en": "Report a bug"}
    }

    @classmethod
    def is_ru(cls) -> bool:
        try:
            from org.telegram.messenger import LocaleController
            lang = str(LocaleController.getInstance().getCurrentLocale().getLanguage() or "").lower()
            return lang in ("ru", "be", "uk", "kk")
        except Exception:
            return False

    @classmethod
    def tr(cls, key: str) -> str:
        entry = cls._TEXTS.get(key, {})
        return entry.get("ru" if cls.is_ru() else "en", entry.get("en", key))

    def __init__(self, plugin, icon_sticker=None):
        self.plugin = plugin
        self.icon_sticker = icon_sticker or getattr(plugin, "__icon__", "MaxExteraPluginsStickers/1")
        self._stopped = False
        self._not_sub_verified = False
        self._recheck_on_resume = False
        self._dialogs_hooks = []

    def _get_global_prefs(self):
        try:
            from org.telegram.messenger import ApplicationLoader
            ctx = ApplicationLoader.applicationContext
            if ctx is not None:
                return ctx.getSharedPreferences(self.GLOBAL_PREFS_NAME, 0)
        except Exception:
            pass
        return None

    def _get_g_bool(self, key: str, default: bool = False) -> bool:
        try:
            prefs = self._get_global_prefs()
            if prefs is not None:
                return bool(prefs.getBoolean(key, default))
        except Exception:
            pass
        return default

    def _set_g_bool(self, key: str, val: bool):
        try:
            prefs = self._get_global_prefs()
            if prefs is not None:
                prefs.edit().putBoolean(key, bool(val)).apply()
        except Exception:
            pass

    def _get_g_long(self, key: str, default: int = 0) -> int:
        try:
            prefs = self._get_global_prefs()
            if prefs is not None:
                return int(prefs.getLong(key, int(default)))
        except Exception:
            pass
        return int(default)

    def _set_g_long(self, key: str, val: int):
        try:
            prefs = self._get_global_prefs()
            if prefs is not None:
                prefs.edit().putLong(key, int(val)).apply()
        except Exception:
            pass

    def _get_g_str(self, key: str, default=None):
        try:
            prefs = self._get_global_prefs()
            if prefs is not None:
                return prefs.getString(key, default)
        except Exception:
            pass
        return default

    def _set_g_str(self, key: str, val: str):
        try:
            prefs = self._get_global_prefs()
            if prefs is not None:
                prefs.edit().putString(key, str(val)).apply()
        except Exception:
            pass

    def _is_globally_dismissed(self) -> bool:
        if self._get_g_bool("sub_card_dismissed", False):
            return True
        try:
            if bool(self.plugin.get_setting("never_show_sub_prompt", False)):
                self._set_g_bool("sub_card_dismissed", True)
                return True
        except Exception:
            pass
        return False

    def _is_globally_subscribed(self) -> bool:
        if self._get_g_bool("sub_was_subscribed", False):
            return True
        try:
            if bool(self.plugin.get_setting("was_subscribed", False)):
                self._set_g_bool("sub_was_subscribed", True)
                return True
        except Exception:
            pass
        return False

    def on_load(self):
        self._stopped = False
        self._not_sub_verified = False
        self._recheck_on_resume = False
        if not self._is_globally_dismissed() and not self._is_globally_subscribed():
            self._ensure_channel_resolved_async()
            self._install_dialogs_hooks()
            self._check_initial_subscription_flow()

    def on_event(self, event_type):
        try:
            if self._stopped or not self._recheck_on_resume:
                return
            if self._is_globally_dismissed() or self._is_globally_subscribed():
                self._recheck_on_resume = False
                self._hide_hint_now()
                return
            name = str(event_type).upper()
            if name.endswith("START") or name.endswith("RESUME"):
                self._recheck_on_resume = False
                def _bg_check():
                    try:
                        if self._stopped:
                            return
                        if self.is_subscribed():
                            self._set_g_bool("sub_was_subscribed", True)
                            try:
                                self.plugin.set_setting("was_subscribed", True)
                            except Exception:
                                pass
                            self._not_sub_verified = False
                            self._hide_hint_now()
                    except Exception:
                        pass
                from client_utils import run_on_queue, EXTERNAL_NETWORK_QUEUE
                run_on_queue(_bg_check, EXTERNAL_NETWORK_QUEUE)
        except Exception:
            pass

    def on_unload(self):
        self._stopped = True
        self._unhook_dialogs()

    def is_allowed(self) -> bool:
        return True

    def _get_links(self) -> dict:
        return self.DEFAULT_LINKS

    def _ensure_channel_resolved_async(self):
        def worker():
            try:
                if self._stopped:
                    return
                cid = self._get_g_long("resolved_channel_id", 0) or int(self.plugin.get_setting("resolved_channel_id", 0) or 0)
                if not cid:
                    links = self._get_links()
                    self._resolve_channel_in_telegram(links.get("channel_username", "MaxExteraPlugins"))
            except Exception:
                pass
        from client_utils import run_on_queue, EXTERNAL_NETWORK_QUEUE
        run_on_queue(worker, EXTERNAL_NETWORK_QUEUE)

    def _open_url(self, url: str, view=None):
        try:
            from org.telegram.messenger.browser import Browser
            from org.telegram.messenger import ApplicationLoader
            from client_utils import get_last_fragment
            ctx = None
            if view is not None:
                ctx = view.getContext()
            if ctx is None:
                frag = get_last_fragment()
                if frag is not None:
                    ctx = frag.getParentActivity()
            if ctx is None:
                ctx = ApplicationLoader.applicationContext
            Browser.openUrl(ctx, url)
        except Exception:
            pass

    def _resolve_channel_in_telegram(self, username: str):
        try:
            from org.telegram.messenger import UserConfig, MessagesController
            from org.telegram.tgnet import ConnectionsManager
            from client_utils import RequestCallback
            from java import jclass as _jclass
            clean_user = str(username or "").lstrip("@")
            if not clean_user:
                return
            acc = int(UserConfig.selectedAccount)
            mc = MessagesController.getInstance(acc)
            if not mc:
                return
            req = None
            for _cls_name in ("org.telegram.tlgen.TLMethod_contacts_resolveUsername", "org.telegram.tgnet.TLRPC$TL_contacts_resolveUsername"):
                try:
                    _c = _jclass(_cls_name)
                    if _c is not None:
                        req = _c()
                        break
                except Exception:
                    pass
            if req is None:
                return
            req.username = clean_user
            helper_ref = self
            def _on_resolved(response, error):
                try:
                    if helper_ref._stopped or error is not None or response is None:
                        return
                    chats = getattr(response, "chats", None)
                    if chats is not None and chats.size() > 0:
                        try:
                            MessagesController.getInstance(acc).putChats(chats, False)
                        except Exception:
                            pass
                        c = chats.get(0)
                        cid = int(getattr(c, "id", 0) or 0)
                        if cid > 0:
                            helper_ref._set_g_long("resolved_channel_id", cid)
                            try:
                                helper_ref.plugin.set_setting("resolved_channel_id", cid)
                            except Exception:
                                pass
                except Exception:
                    pass
            ConnectionsManager.getInstance(acc).sendRequest(req, RequestCallback(_on_resolved, acc))
        except Exception:
            pass

    def is_subscribed(self) -> bool:
        try:
            from org.telegram.messenger import UserConfig, MessagesController, MessagesStorage
            from java.lang import Long as JLong
            links = self._get_links()
            target = str(links.get("channel_username", "MaxExteraPlugins") or "MaxExteraPlugins").lower().lstrip("@")
            saved_cid = self._get_g_long("resolved_channel_id", 0) or int(self.plugin.get_setting("resolved_channel_id", 0) or 0)

            for acc in range(UserConfig.MAX_ACCOUNT_COUNT):
                try:
                    uconf = UserConfig.getInstance(acc)
                    if not uconf.isClientActivated():
                        continue

                    mc = MessagesController.getInstance(acc)
                    storage = MessagesStorage.getInstance(acc)

                    # 1. In-memory check by resolved_channel_id
                    if saved_cid and mc is not None:
                        try:
                            c = mc.getChat(JLong(saved_cid))
                            if c is not None:
                                left = bool(getattr(c, "left", True))
                                kicked = bool(getattr(c, "kicked", False))
                                if not left and not kicked:
                                    return True
                        except Exception:
                            pass

                    # 2. In-memory check by username
                    if mc is not None:
                        try:
                            chat = mc.getUserOrChat(target)
                            if chat is not None:
                                cid = int(getattr(chat, "id", 0) or 0)
                                if cid and not saved_cid:
                                    saved_cid = cid
                                    self._set_g_long("resolved_channel_id", cid)
                                    try:
                                        self.plugin.set_setting("resolved_channel_id", cid)
                                    except Exception:
                                        pass
                                left = bool(getattr(chat, "left", True))
                                kicked = bool(getattr(chat, "kicked", False))
                                if not left and not kicked:
                                    return True
                        except Exception:
                            pass

                    # 3. In-memory dialogs check
                    if mc is not None:
                        try:
                            dialog_lists = []
                            d_chan = getattr(mc, "dialogsChannelsOnly", None)
                            if d_chan is not None and d_chan.size() > 0:
                                dialog_lists.append(d_chan)
                            d_all = mc.getAllDialogs() if hasattr(mc, "getAllDialogs") else getattr(mc, "allDialogs", None)
                            if d_all is not None and d_all.size() > 0:
                                dialog_lists.append(d_all)

                            for d_list in dialog_lists:
                                limit = min(d_list.size(), 300)
                                for i in range(limit):
                                    d = d_list.get(i)
                                    did = getattr(d, "id", 0)
                                    if did < 0:
                                        cid = -did
                                        if saved_cid and cid == saved_cid:
                                            c = mc.getChat(JLong(cid))
                                            if c is not None:
                                                left = bool(getattr(c, "left", True))
                                                kicked = bool(getattr(c, "kicked", False))
                                                if not left and not kicked:
                                                    return True
                                        else:
                                            c = mc.getChat(JLong(cid))
                                            if c is not None:
                                                uname = str(getattr(c, "username", "") or "").lower()
                                                if uname == target:
                                                    if not saved_cid:
                                                        saved_cid = cid
                                                        self._set_g_long("resolved_channel_id", cid)
                                                        try:
                                                            self.plugin.set_setting("resolved_channel_id", cid)
                                                        except Exception:
                                                            pass
                                                    left = bool(getattr(c, "left", True))
                                                    kicked = bool(getattr(c, "kicked", False))
                                                    if not left and not kicked:
                                                        return True
                        except Exception:
                            pass

                    # 4. Storage check (SQLite on disk)
                    if storage is not None and saved_cid:
                        try:
                            if storage.containsLocalDialog(JLong(-saved_cid)):
                                c_sync = storage.getChatSync(JLong(saved_cid))
                                if c_sync is not None:
                                    left = bool(getattr(c_sync, "left", True))
                                    kicked = bool(getattr(c_sync, "kicked", False))
                                    if not left and not kicked:
                                        return True
                                else:
                                    return True
                        except Exception:
                            pass

                        try:
                            db = storage.getDatabase()
                            if db is not None:
                                cur = db.queryFinalized("SELECT did FROM dialogs WHERE did = ?", [JLong(-saved_cid)])
                                if cur is not None:
                                    has_row = bool(cur.next())
                                    cur.dispose()
                                    if has_row:
                                        return True
                        except Exception:
                            pass
                except Exception:
                    pass
        except Exception:
            pass
        return False

    def _build_author_items(self):
        from ui.settings import Header, Text
        links = self._get_links()
        buttons_config = links.get("buttons")

        author_items = []
        if isinstance(buttons_config, list):
            for btn in buttons_config:
                if not isinstance(btn, dict):
                    continue
                raw_url = btn.get("url")
                if isinstance(raw_url, dict):
                    keys = [
                        getattr(self.plugin, "id", None),
                        globals().get("__id__", None),
                        globals().get("__name__", None),
                        self.plugin.__class__.__name__
                    ]
                    keys += [k.lower() for k in keys if isinstance(k, str)]
                    resolved_url = ""
                    for k in keys:
                        if k and k in raw_url:
                            resolved_url = str(raw_url[k] or "").strip()
                            if resolved_url:
                                break
                    url = resolved_url
                elif isinstance(raw_url, str):
                    url = raw_url.strip()
                else:
                    url = ""

                if not url:
                    continue

                title_data = btn.get("title")
                if isinstance(title_data, dict):
                    title = title_data.get("ru" if self.is_ru() else "en") or title_data.get("en") or title_data.get("ru") or ""
                elif isinstance(title_data, str) and title_data:
                    title = title_data
                else:
                    title = btn.get("title_ru" if self.is_ru() else "title_en") or btn.get("title_ru") or btn.get("title_en") or ""

                if not title:
                    continue
                icon = str(btn.get("icon") or "msg_channel").strip()

                def make_click(u):
                    return lambda v=None: self._open_url(u, v)

                author_items.append(Text(text=title, icon=icon, on_click=make_click(url)))
        else:
            for k, text_key, icon_name in [
                ("channel_url", "settings_channel", "msg_channel"),
                ("bug_report_url", "settings_bug_report", "msg_help")
            ]:
                u = str(links.get(k) or "").strip()
                if u:
                    author_items.append(Text(text=self.tr(text_key), icon=icon_name, on_click=lambda v=None, target_u=u: self._open_url(target_u, v)))

        hdr = links.get("header") or "MaxExteraPlugins"
        if isinstance(hdr, dict):
            hdr_text = hdr.get("ru" if self.is_ru() else "en") or hdr.get("ru") or hdr.get("en") or "MaxExteraPlugins"
        else:
            hdr_text = str(hdr)
        return hdr_text, author_items

    def append_settings(self, original_items=None) -> list:
        from ui.settings import Header, Divider

        if original_items and any(getattr(x, "text", "") == "MaxExteraPlugins" for x in original_items if type(x).__name__ == "Header"):
            return original_items

        hdr_text, author_items = self._build_author_items()
        res = list(original_items) if original_items else []
        if author_items:
            if res and type(res[-1]).__name__ != "Divider":
                res.append(Divider())
            res.append(Header(text=hdr_text))
            res.extend(author_items)
        return res

    def prepend_settings(self, original_items=None) -> list:
        return self.append_settings(original_items)

    def _is_main_dialogs_screen(self, fragment) -> bool:
        try:
            if fragment is None:
                return False
            if str(fragment.getClass().getName()) != "org.telegram.ui.DialogsActivity":
                return False
            from hook_utils import get_private_field
            try:
                fid = get_private_field(fragment, "folderId")
                if fid is not None and int(fid) != 0:
                    return False
            except Exception:
                pass
            try:
                only_sel = get_private_field(fragment, "onlySelect")
                if bool(only_sel):
                    return False
            except Exception:
                pass
            return True
        except Exception:
            return False

    def _get_current_dialogs_fragment(self):
        try:
            from java import jclass
            LaunchActivity = jclass("org.telegram.ui.LaunchActivity")
            if hasattr(LaunchActivity, "getLastFragmentIncludeMainTabs"):
                f = LaunchActivity.getLastFragmentIncludeMainTabs()
                if f is not None and self._is_main_dialogs_screen(f):
                    return f
        except Exception:
            pass
        try:
            from client_utils import get_last_fragment
            f = get_last_fragment()
            if f is not None and self._is_main_dialogs_screen(f):
                return f
        except Exception:
            pass
        return None

    def _install_dialogs_hooks(self):
        if self._dialogs_hooks:
            return
        try:
            from hook_utils import find_class
            from base_plugin import MethodHook
            hook_all = getattr(self.plugin, "hook_all_methods", None)
            if hook_all is None:
                return
            dialogs_clazz = find_class("org.telegram.ui.DialogsActivity")
            if dialogs_clazz is None:
                return
            helper_ref = self

            class _MepDialogsHook(MethodHook):
                def after_hooked_method(self, param):
                    try:
                        if helper_ref._stopped or not helper_ref._not_sub_verified:
                            return
                        if helper_ref._is_globally_dismissed() or helper_ref._is_globally_subscribed():
                            helper_ref._hide_hint_on_fragment(param.thisObject)
                            return
                        helper_ref._show_hint_on_fragment(param.thisObject)
                    except Exception:
                        pass

            h_cls = _MepDialogsHook()
            for mname in ("onResume", "onBecomeFullyVisible"):
                try:
                    uh = hook_all(dialogs_clazz, mname, h_cls)
                    if uh is not None:
                        if isinstance(uh, (list, tuple, set)):
                            self._dialogs_hooks.extend([h for h in uh if h is not None])
                        else:
                            self._dialogs_hooks.append(uh)
                except Exception:
                    pass
        except Exception:
            pass

    def _unhook_dialogs(self):
        unhook = getattr(self.plugin, "unhook_method", None)
        if unhook is not None:
            for h in self._dialogs_hooks:
                try:
                    unhook(h)
                except Exception:
                    pass
        self._dialogs_hooks = []

    def _dismiss_hint_forever(self, top_panel, cell):
        self._set_g_bool("sub_card_dismissed", True)
        self._not_sub_verified = False
        self._recheck_on_resume = False
        self._unhook_dialogs()
        try:
            from android.view import View
            if top_panel is not None and cell is not None:
                if hasattr(top_panel, "setViewVisible"):
                    top_panel.setViewVisible(cell, False)
                else:
                    cell.setVisibility(View.GONE)
        except Exception:
            pass

    def _hide_hint_on_fragment(self, fragment):
        try:
            if fragment is None:
                return
            from hook_utils import get_private_field
            from android.view import View
            top_panel = get_private_field(fragment, "topPanelLayout")
            if top_panel is None:
                return
            cell = top_panel.findViewWithTag(self.HINT_TAG)
            if cell is not None:
                if hasattr(top_panel, "setViewVisible"):
                    top_panel.setViewVisible(cell, False)
                else:
                    cell.setVisibility(View.GONE)
        except Exception:
            pass

    def _hide_hint_now(self):
        def _ui():
            try:
                self._hide_hint_on_fragment(self._get_current_dialogs_fragment())
            except Exception:
                pass
        try:
            from android_utils import run_on_ui_thread
            run_on_ui_thread(_ui)
        except Exception:
            pass

    def _show_hint_on_fragment(self, fragment):
        try:
            if self._stopped or not self._is_main_dialogs_screen(fragment):
                return
            if self._is_globally_dismissed() or self._is_globally_subscribed():
                self._hide_hint_on_fragment(fragment)
                return
            from hook_utils import get_private_field
            from android.view import View
            top_panel = get_private_field(fragment, "topPanelLayout")
            if top_panel is None:
                return

            cell = None
            try:
                cell = top_panel.findViewWithTag(self.HINT_TAG)
            except Exception:
                cell = None

            if cell is not None:
                try:
                    if cell.getVisibility() == View.VISIBLE:
                        return
                except Exception:
                    pass

            if cell is None:
                from hook_utils import find_class
                from android_utils import OnClickListener
                hint_cls = find_class("org.telegram.ui.Cells.DialogsHintCell")
                if hint_cls is None:
                    return
                ctx = top_panel.getContext()
                if ctx is None:
                    return
                cell = hint_cls(ctx)
                try:
                    cell.setTag(self.HINT_TAG)
                except Exception:
                    pass
                try:
                    from org.telegram.ui.ActionBar import Theme
                    cell.setBackground(Theme.getSelectorDrawable(False))
                except Exception:
                    pass
                top_panel.addView(cell)

            title = self.tr("hint_title")
            sub = self.tr("hint_subtitle")
            try:
                cell.setText(title, sub, False, False)
            except Exception:
                try:
                    cell.setText(title, sub)
                except Exception:
                    pass

            from android_utils import OnClickListener
            links = self._get_links()
            url = str(links.get("channel_url") or "https://t.me/MaxExteraPlugins")

            def _on_click(v):
                self._recheck_on_resume = True
                self._open_url(url, v)

            def _on_close(v):
                self._dismiss_hint_forever(top_panel, cell)

            cell.setOnClickListener(OnClickListener(_on_click))
            try:
                cell.setOnCloseListener(OnClickListener(_on_close))
            except Exception:
                pass
            try:
                cell.updateColors()
            except Exception:
                pass
            try:
                if hasattr(top_panel, "setViewVisible"):
                    top_panel.setViewVisible(cell, True)
                else:
                    cell.setVisibility(View.VISIBLE)
            except Exception:
                pass
        except Exception:
            pass

    def _check_initial_subscription_flow(self):
        def flow():
            try:
                if self._stopped or self._is_globally_dismissed() or self._is_globally_subscribed():
                    return
                if self.is_subscribed():
                    self._set_g_bool("sub_was_subscribed", True)
                    try:
                        self.plugin.set_setting("was_subscribed", True)
                    except Exception:
                        pass
                    self._unhook_dialogs()
                    return
                if self._stopped or self._is_globally_dismissed():
                    return
                self._not_sub_verified = True
                def _ui():
                    try:
                        if self._stopped or self._is_globally_dismissed() or self._is_globally_subscribed():
                            return
                        frag = self._get_current_dialogs_fragment()
                        if frag is not None:
                            self._show_hint_on_fragment(frag)
                    except Exception:
                        pass
                from android_utils import run_on_ui_thread
                run_on_ui_thread(_ui)
            except Exception:
                pass
        from client_utils import run_on_queue, EXTERNAL_NETWORK_QUEUE
        run_on_queue(flow, EXTERNAL_NETWORK_QUEUE, 1500)



class SearchBarControlPlugin(BasePlugin):
    def _get_dialogs_fragment(self):
        try:
            from java import jclass as _jclass
            LaunchActivity = _jclass("org.telegram.ui.LaunchActivity")
            if hasattr(LaunchActivity, "getLastFragmentIncludeMainTabs"):
                f = LaunchActivity.getLastFragmentIncludeMainTabs()
                if f is not None:
                    return f
        except Exception:
            pass
        try:
            return get_last_fragment()
        except Exception:
            return None

    def _restore_top_chat(self, frag, on_resume_hook):
        try:
            scroll_hook = getattr(self, "_scroll_hook", None)
            if scroll_hook is None or on_resume_hook is None:
                return
            if not scroll_hook._should_pin(frag):
                return
            info = on_resume_hook._get_top_info(frag)
            if info is None:
                return
            vp, lv, lm, fp, toff, ttop = info
            if lv.getScrollState() != 0:
                return
            vp_ty = float(vp.getTranslationY())
            lv_ty = float(lv.getTranslationY())
            right_c = scroll_hook._get_field(frag, "rightSlidingDialogContainer")
            in_right = False
            try:
                in_right = bool(right_c is not None and right_c.hasFragment())
            except Exception:
                pass
            p_am = scroll_hook._get_field(frag, "progressToActionMode")
            in_am = (p_am is not None and float(p_am) > 0.01)

            need_layout = False
            ab_h = 0
            ft_h = 0
            search_h = int(scroll_hook._get_search_dp())
            p_top = int(lv.getPaddingTop())
            try:
                ab = scroll_hook._get_field(frag, "actionBar")
                ab_h = int(ab.getMeasuredHeight()) if ab is not None else 0
                ft = scroll_hook._get_field(frag, "filterTabsView")
                ft_h = int(ft.getMeasuredHeight()) if (ft is not None and ft.getVisibility() == 0) else 0
                if ab_h > 0 and p_top < (ab_h + ft_h + search_h - 4):
                    need_layout = True
            except Exception:
                pass

            if not in_right and not in_am:
                if abs(vp_ty) > 0.5:
                    vp.setTranslationY(jfloat(0.0))
                    need_layout = True
                if abs(lv_ty) > 0.5:
                    lv.setTranslationY(jfloat(0.0))
                    need_layout = True

            holder = lv.findViewHolderForAdapterPosition(fp)
            top_val = int(holder.itemView.getTop()) if holder is not None else None
            max_shift = search_h + int(scroll_hook._get_dp81()) + 24
            shifted = (top_val is not None and (ttop - max_shift) <= top_val < ttop)

            if need_layout:
                try:
                    ft = scroll_hook._get_field(frag, "filterTabsView")
                    if ft is not None and ft.getVisibility() == 0:
                        anim_ft = scroll_hook._get_field(frag, "animatorFilterTabsVisible")
                        if anim_ft is not None and float(anim_ft.getFloatValue()) < 0.99:
                            anim_ft.setValue(True, False)
                        try:
                            m_ft = scroll_hook._resolve_method(frag, "checkUi_filterTabsVisible")
                            if m_ft is not None:
                                m_ft.invoke(frag)
                        except Exception:
                            pass
                except Exception:
                    pass
                try:
                    scroll_hook._set_field(frag, "scrollAdditionalOffset", jfloat(0.0))
                    scroll_hook._set_field(vp, "pageAdditionalOffset", jfloat(0.0))
                    scroll_hook._set_field(frag, "invalidateScrollY", True)
                except Exception:
                    pass
                lm.scrollToPositionWithOffset(fp, toff)
                scroll_hook._call_set_scroll_y(frag, toff)
                lv.requestLayout()
                fv = scroll_hook._get_field(frag, "fragmentView")
                if fv is not None:
                    fv.requestLayout()
                    fv.invalidate()
            elif shifted:
                try:
                    scroll_hook._set_field(frag, "scrollAdditionalOffset", jfloat(0.0))
                    scroll_hook._set_field(vp, "pageAdditionalOffset", jfloat(0.0))
                    scroll_hook._set_field(frag, "invalidateScrollY", True)
                except Exception:
                    pass
                lm.scrollToPositionWithOffset(fp, toff)
                scroll_hook._call_set_scroll_y(frag, toff)
                try:
                    delta = int(top_val - ttop)
                    if delta < 0:
                        lv.scrollBy(0, delta)
                except Exception:
                    pass
                fv = scroll_hook._get_field(frag, "fragmentView")
                if fv is not None:
                    fv.invalidate()
        except Exception:
            pass

    def on_app_event(self, event_type):
        if hasattr(self, "_author_helper"):
            self._author_helper.on_event(event_type)
        try:
            name = str(event_type).upper()
            if name.endswith("RESUME") or name.endswith("START"):
                scroll_hook = getattr(self, "_scroll_hook", None)
                on_resume_hook = getattr(self, "_on_resume_hook", None)
                if scroll_hook is not None:
                    def check_resume():
                        try:
                            frag = self._get_dialogs_fragment()
                            cls = find_class("org.telegram.ui.DialogsActivity")
                            if frag is not None and cls is not None and cls.isInstance(frag):
                                scroll_hook._last_instance = frag
                                scroll_hook._ensure_lm_hooked(frag)
                                scroll_hook._ensure_search_visible(frag)
                                scroll_hook.apply_style(frag)
                                self._restore_top_chat(frag, on_resume_hook)
                        except Exception:
                            pass
                    run_on_ui_thread(check_resume)
                    run_on_ui_thread(check_resume, 300)
        except Exception:
            pass

    def on_plugin_load(self):
        self._pin_mode = int(self.get_setting("pin_mode", 0) or 0)
        self._collapse_stories = bool(self.get_setting("collapse_stories", False))
        self._author_helper = AuthorChannelHelper(self, icon_sticker="MaxExteraPluginsStickers/3")
        self._author_helper.on_load()
        cls = find_class("org.telegram.ui.DialogsActivity")
        if not cls:
            return

        scroll_hook = ScrollYHook(self)
        self._scroll_hook = scroll_hook

        try:
            self.hook_all_methods(cls, "setScrollY", scroll_hook)
        except Exception:
            pass

        try:
            self.hook_all_methods(cls, "getMaxScrollYOffset", GetMaxScrollYOffsetHook(scroll_hook))
        except Exception:
            pass

        gsh_hook = GetSearchFieldHeightHook(scroll_hook)
        try:
            self.hook_all_methods(cls, "getSearchFieldHeight", gsh_hook)
        except Exception:
            pass
        try:
            self.hook_all_methods(cls, "-$$Nest$mgetSearchFieldHeight", gsh_hook)
        except Exception:
            pass

        try:
            self.hook_all_methods(cls, "checkUi_searchFieldVisibility", CheckSearchVisibilityHook(scroll_hook))
        except Exception:
            pass

        try:
            self.hook_all_methods(cls, "checkUi_itemSearchVisibility", CheckItemSearchVisibilityHook(scroll_hook))
        except Exception:
            pass

        on_resume_hook = OnResumeHook(scroll_hook)
        self._on_resume_hook = on_resume_hook
        try:
            self.hook_all_methods(cls, "onResume", on_resume_hook)
        except Exception:
            pass

        try:
            self.hook_all_methods(cls, "showSearch", ShowSearchHook(scroll_hook, on_resume_hook))
        except Exception:
            pass

        try:
            self.hook_all_methods(cls, "onTransitionAnimationEnd", OnTransitionEndHook(scroll_hook, on_resume_hook))
        except Exception:
            pass

        try:
            self.hook_all_methods(cls, "createView", CreateViewHook(scroll_hook))
        except Exception:
            pass

        try:
            self.hook_all_methods(cls, "updateStoriesVisibility", UpdateHasStoriesHook(scroll_hook))
        except Exception:
            pass

        def sync_existing():
            try:
                frag = self._get_dialogs_fragment()
                if frag is None or not cls.isInstance(frag):
                    return
                scroll_hook._last_instance = frag
                scroll_hook._ensure_lm_hooked(frag)
                if not scroll_hook._should_pin(frag):
                    return
                collapse = self._collapse_stories
                is_archive = (scroll_hook._get_folder_id(frag) == 1)
                if collapse and not is_archive and not scroll_hook._expanded_by_user:
                    scroll_hook._force_collapsed_stories(frag)
                has_stories = (scroll_hook._get_field(frag, "hasStories") == True)
                if collapse and not is_archive and not scroll_hook._expanded_by_user:
                    has_stories = False
                min_y = -scroll_hook._get_dp81() if has_stories else 0.0
                sy = scroll_hook._get_field(frag, "scrollYOffset")
                if sy is None or float(sy) < min_y:
                    scroll_hook._call_set_scroll_y(frag, min_y)
                scroll_hook._ensure_search_visible(frag)
                scroll_hook.apply_style(frag)
                self._restore_top_chat(frag, on_resume_hook)
            except Exception:
                pass

        run_on_ui_thread(sync_existing)
        run_on_ui_thread(sync_existing, 300)
        run_on_ui_thread(sync_existing, 800)
        run_on_ui_thread(sync_existing, 1500)
        run_on_ui_thread(sync_existing, 2500)
        run_on_ui_thread(sync_existing, 4000)

        try:
            self.hook_all_methods(cls, "onBecomeFullyVisible", OnBecomeVisibleHook(scroll_hook, on_resume_hook))
        except Exception:
            pass

        try:
            self.hook_all_methods(
                cls, "scrollToTop", ScrollToTopHook(scroll_hook)
            )
        except Exception:
            pass

        stories_cls = find_class(
            "org.telegram.ui.Stories.DialogStoriesCell"
        )
        if stories_cls:
            try:
                self.hook_all_methods(
                    stories_cls,
                    "openSelfStories",
                    OpenSelfStoriesHook(scroll_hook),
                )
            except Exception:
                pass

    def _open_internal(self, url):
        def handler(view):
            try:
                from org.telegram.messenger.browser import Browser
                ctx = view.getContext()
                Browser.openAsInternalIntent(ctx, url)
            except Exception:
                pass
        return handler

    def _open_telegraph(self, url):
        def handler(view):
            try:
                from android.net import Uri
                from org.telegram.messenger.browser import Browser
                ctx = view.getContext()
                Browser.openUrl(ctx, Uri.parse(url), True, True)
            except Exception:
                pass
        return handler

    def _on_pin_mode_change(self, new_value):
        try:
            self._pin_mode = int(new_value)
        except Exception:
            self._pin_mode = 0

    def _on_collapse_stories_change(self, new_value):
        self._collapse_stories = bool(new_value)

    def _on_style_change(self, new_value=None):
        try:
            self._refresh_previews()
            hook = getattr(self, "_scroll_hook", None)
            if hook is not None and hook._last_instance is not None:
                hook._style_applied = False
                run_on_ui_thread(lambda: hook.apply_style(hook._last_instance))
        except Exception:
            pass

    def _style_preview_bar(self, bar, search_icon, hint_view, close_icon, radius_badge=None, radius_override=None):
        try:
            from org.telegram.messenger import AndroidUtilities
            from org.telegram.ui.ActionBar import Theme
            from android.graphics.drawable import GradientDrawable
            from android.graphics import PorterDuff, PorterDuffColorFilter

            dp = AndroidUtilities.dp
            bg_color = parse_color(self.get_setting("panel_bg_color", ""))
            text_color = parse_color(self.get_setting("panel_text_color", ""))
            icon_color = parse_color(self.get_setting("panel_icon_color", ""))
            radius_str = radius_override if radius_override is not None else self.get_setting("panel_radius", "")

            radius = 24.0
            has_custom_radius = False
            if radius_str is not None and str(radius_str).strip():
                try:
                    radius = max(0.0, float(str(radius_str).strip()))
                    has_custom_radius = True
                except Exception:
                    radius = 24.0

            default_bg = Theme.multAlpha(Theme.getColor(Theme.key_windowBackgroundWhiteBlackText), 0.08)
            default_text = Theme.getColor(Theme.key_windowBackgroundWhiteGrayText)

            drawable = GradientDrawable()
            drawable.setColor(bg_color if bg_color is not None else default_bg)
            drawable.setCornerRadius(jfloat(float(dp(jfloat(radius)))))
            bar.setBackground(drawable)

            effective_text = text_color if text_color is not None else default_text
            hint_view.setTextColor(effective_text)

            effective_icon = icon_color if icon_color is not None else effective_text
            cf = PorterDuffColorFilter(effective_icon, PorterDuff.Mode.SRC_IN)
            search_icon.setColorFilter(cf)
            close_icon.setColorFilter(cf)

            if radius_badge is not None:
                if has_custom_radius:
                    r_label = f"{int(radius)} dp" if float(radius).is_integer() else f"{radius:.1f} dp"
                else:
                    r_label = "По умолчанию · 24 dp" if is_ru_locale() else "Default · 24 dp"
                radius_badge.setText(r_label)
        except Exception:
            pass

    def _refresh_previews(self):
        previews = getattr(self, "_preview_refs", None)
        if not previews:
            return
        alive = []
        for ref in previews:
            parts = ref.get("bar_ref")
            bar = parts() if parts is not None else None
            if bar is not None:
                self._style_preview_bar(
                    bar,
                    ref["search"],
                    ref["hint"],
                    ref["close"],
                    radius_badge=ref.get("badge"),
                )
                alive.append(ref)
        self._preview_refs = alive

    def _build_preview_bar(self, context):
        from android.view import ViewGroup, Gravity
        from android.widget import FrameLayout, ImageView, TextView
        from org.telegram.messenger import R as TelegramR

        bar = FrameLayout(context)
        bar.setElevation(jfloat(0.0))

        search_icon = ImageView(context)
        search_icon.setScaleType(ImageView.ScaleType.CENTER)
        search_icon.setImageResource(TelegramR.drawable.outline_search_1_24)
        si_lp = FrameLayout.LayoutParams(_m3_dp(24), _m3_dp(24), Gravity.CENTER_VERTICAL | Gravity.LEFT)
        si_lp.leftMargin = _m3_dp(12)
        bar.addView(search_icon, si_lp)

        hint_view = TextView(context)
        hint_view.setText("Поиск чатов" if is_ru_locale() else "Search chats")
        hint_view.setTextSize(1, jfloat(15.0))
        hint_view.setSingleLine(True)
        hint_lp = FrameLayout.LayoutParams(
            ViewGroup.LayoutParams.WRAP_CONTENT,
            ViewGroup.LayoutParams.WRAP_CONTENT,
            Gravity.CENTER_VERTICAL | Gravity.LEFT,
        )
        hint_lp.leftMargin = _m3_dp(48)
        hint_lp.rightMargin = _m3_dp(48)
        bar.addView(hint_view, hint_lp)

        close_icon = ImageView(context)
        close_icon.setScaleType(ImageView.ScaleType.CENTER)
        close_icon.setImageResource(TelegramR.drawable.miniplayer_close)
        close_icon.setAlpha(jfloat(0.55))
        ci_lp = FrameLayout.LayoutParams(_m3_dp(24), _m3_dp(24), Gravity.CENTER_VERTICAL | Gravity.RIGHT)
        ci_lp.rightMargin = _m3_dp(12)
        bar.addView(close_icon, ci_lp)

        return bar, search_icon, hint_view, close_icon

    def _dismiss_style_sheet(self):
        sheet = getattr(self, "_style_sheet", None)
        self._style_sheet = None
        if sheet is not None:
            try:
                sheet.dismiss()
            except Exception:
                pass

    def _show_style_editor_sheet(self, _view=None):
        def show():
            self._dismiss_style_sheet()
            try:
                from android.app import Dialog
                from android.content import DialogInterface
                from android.graphics.drawable import ColorDrawable
                from android.text import InputType, TextWatcher
                from android.view import Gravity, View, ViewGroup, Window
                from android.widget import FrameLayout, LinearLayout, ScrollView, TextView
                from org.telegram.messenger import AndroidUtilities
                from org.telegram.ui.ActionBar import Theme

                frag = get_last_fragment()
                act = frag.getParentActivity() if frag is not None else None
                if act is None:
                    return

                is_ru = is_ru_locale()
                pal = _M3Palette.resolve(act)
                default_bg = Theme.multAlpha(Theme.getColor(Theme.key_windowBackgroundWhiteBlackText), 0.08)
                default_text = Theme.getColor(Theme.key_windowBackgroundWhiteGrayText)

                dlg = Dialog(act)
                dlg.requestWindowFeature(Window.FEATURE_NO_TITLE)

                root = LinearLayout(act)
                root.setOrientation(LinearLayout.VERTICAL)
                root.setBackground(_m3_shape(pal.surface_container_low, 28, 0, 0))
                root.setElevation(jfloat(0.0))
                root.setPadding(_m3_dp(20), _m3_dp(10), _m3_dp(20), _m3_dp(16) + _m3_nav_bottom())

                handle = View(act)
                handle.setBackground(_m3_shape(pal.outline_variant, 999, 999, 0))
                lp_h = LinearLayout.LayoutParams(_m3_dp(36), _m3_dp(4))
                lp_h.gravity = Gravity.CENTER_HORIZONTAL
                lp_h.bottomMargin = _m3_dp(14)
                root.addView(handle, lp_h)

                title = TextView(act)
                title.setText("Кастомизация панели" if is_ru else "Panel Customization")
                title.setTextSize(1, jfloat(20.0))
                title.setTypeface(AndroidUtilities.bold())
                title.setTextColor(pal.on_surface)
                lp_title = LinearLayout.LayoutParams(-1, -2)
                lp_title.bottomMargin = _m3_dp(4)
                root.addView(title, lp_title)

                subtitle = TextView(act)
                subtitle.setText(
                    "Живой предпросмотр, цвета и радиус скругления"
                    if is_ru
                    else "Live preview, colors, and corner radius"
                )
                subtitle.setTextSize(1, jfloat(13.0))
                subtitle.setTextColor(pal.on_surface_variant)
                lp_sub = LinearLayout.LayoutParams(-1, -2)
                lp_sub.bottomMargin = _m3_dp(14)
                root.addView(subtitle, lp_sub)

                scroll = ScrollView(act)
                scroll.setOverScrollMode(View.OVER_SCROLL_NEVER)
                body = LinearLayout(act)
                body.setOrientation(LinearLayout.VERTICAL)

                # Live preview card (20dp flat tonal)
                prev_card = LinearLayout(act)
                prev_card.setOrientation(LinearLayout.VERTICAL)
                prev_card.setBackground(_m3_shape(pal.surface_container, 20, 20, pal.outline_variant))
                prev_card.setElevation(jfloat(0.0))
                prev_card.setPadding(_m3_dp(14), _m3_dp(12), _m3_dp(14), _m3_dp(14))

                prev_hdr = LinearLayout(act)
                prev_hdr.setOrientation(LinearLayout.HORIZONTAL)
                prev_hdr.setGravity(Gravity.CENTER_VERTICAL)

                prev_lbl = TextView(act)
                prev_lbl.setText("Предпросмотр" if is_ru else "Live Preview")
                prev_lbl.setTextSize(1, jfloat(12.5))
                prev_lbl.setTypeface(AndroidUtilities.bold())
                prev_lbl.setTextColor(pal.on_surface_variant)
                prev_hdr.addView(prev_lbl, LinearLayout.LayoutParams(0, -2, jfloat(1.0)))

                sheet_badge = TextView(act)
                sheet_badge.setTextSize(1, jfloat(11.5))
                sheet_badge.setTypeface(AndroidUtilities.bold())
                sheet_badge.setTextColor(pal.on_secondary_container)
                sheet_badge.setBackground(_m3_shape(pal.secondary_container, 999, 999, 0))
                sheet_badge.setPadding(_m3_dp(10), _m3_dp(3), _m3_dp(10), _m3_dp(3))
                prev_hdr.addView(sheet_badge, LinearLayout.LayoutParams(-2, -2))

                lp_ph = LinearLayout.LayoutParams(-1, -2)
                lp_ph.bottomMargin = _m3_dp(10)
                prev_card.addView(prev_hdr, lp_ph)

                bar, si, hi, ci = self._build_preview_bar(act)
                prev_card.addView(bar, LinearLayout.LayoutParams(-1, _m3_dp(48)))
                self._style_preview_bar(bar, si, hi, ci, radius_badge=sheet_badge)

                lp_pc = LinearLayout.LayoutParams(-1, -2)
                lp_pc.bottomMargin = _m3_dp(12)
                body.addView(prev_card, lp_pc)

                # Color swatches tonal card (20dp)
                colors_card = LinearLayout(act)
                colors_card.setOrientation(LinearLayout.VERTICAL)
                colors_card.setBackground(_m3_shape(pal.surface_container, 20, 20, pal.outline_variant))
                colors_card.setElevation(jfloat(0.0))
                colors_card.setPadding(_m3_dp(14), _m3_dp(12), _m3_dp(14), _m3_dp(14))

                c_lbl = TextView(act)
                c_lbl.setText("Цвета панели" if is_ru else "Panel Colors")
                c_lbl.setTextSize(1, jfloat(12.5))
                c_lbl.setTypeface(AndroidUtilities.bold())
                c_lbl.setTextColor(pal.on_surface_variant)
                lp_cl = LinearLayout.LayoutParams(-1, -2)
                lp_cl.bottomMargin = _m3_dp(10)
                colors_card.addView(c_lbl, lp_cl)

                swatch_row = LinearLayout(act)
                swatch_row.setOrientation(LinearLayout.HORIZONTAL)
                color_specs = [
                    ("panel_bg_color", "Фон" if is_ru else "Background", default_bg),
                    ("panel_text_color", "Текст" if is_ru else "Hint", default_text),
                    ("panel_icon_color", "Иконки" if is_ru else "Icons", default_text),
                ]
                for idx, (c_key, c_title, c_def) in enumerate(color_specs):
                    cur_c = parse_color(self.get_setting(c_key, ""))
                    dot_c = cur_c if cur_c is not None else c_def

                    chip = LinearLayout(act)
                    chip.setOrientation(LinearLayout.HORIZONTAL)
                    chip.setGravity(Gravity.CENTER)
                    chip.setPadding(_m3_dp(10), _m3_dp(9), _m3_dp(10), _m3_dp(9))
                    chip.setBackground(
                        _m3_ripple(
                            pal.surface_container_high,
                            _m3_with_alpha(pal.on_surface, 0x22),
                            999,
                            999,
                            pal.outline_variant,
                        )
                    )
                    chip.setClickable(True)
                    chip.setFocusable(True)

                    dot = View(act)
                    dot.setBackground(_m3_shape(dot_c, 999, 999, pal.outline))
                    lp_dot = LinearLayout.LayoutParams(_m3_dp(14), _m3_dp(14))
                    lp_dot.rightMargin = _m3_dp(6)
                    chip.addView(dot, lp_dot)

                    ct = TextView(act)
                    ct.setText(c_title)
                    ct.setTextSize(1, jfloat(13.0))
                    ct.setTypeface(AndroidUtilities.bold())
                    ct.setTextColor(pal.on_surface)
                    ct.setSingleLine(True)
                    chip.addView(ct, LinearLayout.LayoutParams(-2, -2))

                    def _make_pick(k, d_col):
                        def _on_pick(_v=None):
                            self._dismiss_style_sheet()
                            self._show_color_picker(k, d_col)
                        return _on_pick

                    c_listener = _m3_make_click(_make_pick(c_key, c_def))
                    chip.setOnClickListener(c_listener)
                    chip.setTag(c_listener)

                    lp_chip = LinearLayout.LayoutParams(0, -2, jfloat(1.0))
                    if idx > 0:
                        lp_chip.leftMargin = _m3_dp(8)
                    swatch_row.addView(chip, lp_chip)

                colors_card.addView(swatch_row, LinearLayout.LayoutParams(-1, -2))
                lp_cc = LinearLayout.LayoutParams(-1, -2)
                lp_cc.bottomMargin = _m3_dp(12)
                body.addView(colors_card, lp_cc)

                # Corner radius tonal card (20dp) with 12dp input + 999dp preset chips
                rad_card = LinearLayout(act)
                rad_card.setOrientation(LinearLayout.VERTICAL)
                rad_card.setBackground(_m3_shape(pal.surface_container, 20, 20, pal.outline_variant))
                rad_card.setElevation(jfloat(0.0))
                rad_card.setPadding(_m3_dp(14), _m3_dp(12), _m3_dp(14), _m3_dp(14))

                r_lbl = TextView(act)
                r_lbl.setText("Закругление углов (dp)" if is_ru else "Corner Radius (dp)")
                r_lbl.setTextSize(1, jfloat(12.5))
                r_lbl.setTypeface(AndroidUtilities.bold())
                r_lbl.setTextColor(pal.on_surface_variant)
                lp_rl = LinearLayout.LayoutParams(-1, -2)
                lp_rl.bottomMargin = _m3_dp(8)
                rad_card.addView(r_lbl, lp_rl)

                cur_radius = str(self.get_setting("panel_radius", "") or "").strip()
                rad_input = _m3_input_box(
                    act,
                    pal,
                    initial_text=cur_radius,
                    hint="Например: 24 (пусто = по умолчанию)" if is_ru else "e.g. 24 (empty = default)",
                    input_type=InputType.TYPE_CLASS_NUMBER | InputType.TYPE_NUMBER_FLAG_DECIMAL,
                )
                lp_ri = LinearLayout.LayoutParams(-1, -2)
                lp_ri.bottomMargin = _m3_dp(10)
                rad_card.addView(rad_input, lp_ri)

                presets = ["0", "8", "14", "20", "24", "32"]
                preset_views = []
                preset_row = LinearLayout(act)
                preset_row.setOrientation(LinearLayout.HORIZONTAL)

                def _update_preset_styles(val_text):
                    clean = str(val_text or "").strip()
                    for p_val, p_btn in preset_views:
                        active = (clean == p_val)
                        bg = pal.primary_container if active else pal.surface_container_high
                        fg = pal.on_primary_container if active else pal.on_surface_variant
                        st = 0 if active else pal.outline_variant
                        p_btn.setTextColor(_to_jint(fg))
                        p_btn.setBackground(_m3_ripple(bg, _m3_with_alpha(fg, 0x24), 999, 999, st))

                for p_idx, p_val in enumerate(presets):
                    def _make_preset(v_str):
                        def _on_preset(_v=None):
                            rad_input.setText(v_str)
                            try:
                                rad_input.setSelection(len(v_str))
                            except Exception:
                                pass
                        return _on_preset

                    p_btn = _m3_pill_button(
                        act,
                        p_val,
                        pal.surface_container_high,
                        pal.on_surface_variant,
                        _m3_with_alpha(pal.on_surface, 0x22),
                        stroke_color=pal.outline_variant,
                        pad_h_dp=6,
                        pad_v_dp=7,
                        text_sp=12.5,
                        on_click=_make_preset(p_val),
                    )
                    lp_pb = LinearLayout.LayoutParams(0, -2, jfloat(1.0))
                    if p_idx > 0:
                        lp_pb.leftMargin = _m3_dp(6)
                    preset_row.addView(p_btn, lp_pb)
                    preset_views.append((p_val, p_btn))

                _update_preset_styles(cur_radius)
                rad_card.addView(preset_row, LinearLayout.LayoutParams(-1, -2))

                plugin_ref = self

                class _RadiusWatcher(dynamic_proxy(TextWatcher)):
                    def beforeTextChanged(self, s, start, count, after):
                        pass

                    def onTextChanged(self, s, start, before, count):
                        txt = str(s or "").strip()
                        plugin_ref._style_preview_bar(bar, si, hi, ci, radius_badge=sheet_badge, radius_override=txt)
                        _update_preset_styles(txt)

                    def afterTextChanged(self, s):
                        pass

                watcher = _RadiusWatcher()
                rad_input.addTextChangedListener(watcher)
                rad_input.setTag(watcher)

                lp_rc = LinearLayout.LayoutParams(-1, -2)
                lp_rc.bottomMargin = _m3_dp(14)
                body.addView(rad_card, lp_rc)

                scroll.addView(body, ViewGroup.LayoutParams(-1, -2))
                root.addView(scroll, LinearLayout.LayoutParams(-1, 0, jfloat(1.0)))

                # Bottom capsule actions
                actions = LinearLayout(act)
                actions.setOrientation(LinearLayout.HORIZONTAL)

                def _on_reset(_v=None):
                    self._dismiss_style_sheet()
                    self._reset_panel_style()

                def _on_apply(_v=None):
                    val = str(rad_input.getText() or "").strip()
                    self.set_setting("panel_radius", val, reload_settings=True)
                    self._on_style_change(val)
                    self._dismiss_style_sheet()

                reset_btn = _m3_pill_button(
                    act,
                    "Сбросить" if is_ru else "Reset",
                    pal.secondary_container,
                    pal.on_secondary_container,
                    _m3_with_alpha(pal.on_secondary_container, 0x24),
                    pad_h_dp=16,
                    pad_v_dp=12,
                    text_sp=14.0,
                    on_click=_on_reset,
                )
                lp_rst = LinearLayout.LayoutParams(0, -2, jfloat(1.0))
                lp_rst.rightMargin = _m3_dp(10)
                actions.addView(reset_btn, lp_rst)

                apply_btn = _m3_pill_button(
                    act,
                    "Применить" if is_ru else "Apply",
                    pal.primary,
                    pal.on_primary,
                    _m3_with_alpha(pal.on_primary, 0x29),
                    pad_h_dp=16,
                    pad_v_dp=12,
                    text_sp=14.0,
                    on_click=_on_apply,
                )
                actions.addView(apply_btn, LinearLayout.LayoutParams(0, -2, jfloat(1.3)))

                root.addView(actions, LinearLayout.LayoutParams(-1, -2))

                dlg.setContentView(root)
                dlg.setCancelable(True)
                dlg.setCanceledOnTouchOutside(True)

                class _SheetDismiss(dynamic_proxy(DialogInterface.OnDismissListener)):
                    def onDismiss(self, _d):
                        if plugin_ref._style_sheet == dlg:
                            plugin_ref._style_sheet = None

                d_cb = _SheetDismiss()
                dlg.setOnDismissListener(d_cb)
                root.setTag(d_cb)

                win = dlg.getWindow()
                if win is not None:
                    win.setBackgroundDrawable(ColorDrawable(0))
                    win.setLayout(-1, -2)
                    win.setGravity(Gravity.BOTTOM)

                dlg.show()
                self._style_sheet = dlg
            except Exception:
                pass

        run_on_ui_thread(show)

    def _preview_item(self):
        if getattr(self, "_preview_factory", None) is None:
            plugin = self
            if not hasattr(self, "_preview_refs"):
                self._preview_refs = []

            def create_view(context, list_view, account, guid, provider):
                from android.view import ViewGroup, Gravity
                from android.widget import FrameLayout, LinearLayout, TextView
                from org.telegram.messenger import AndroidUtilities
                from java.lang.ref import WeakReference

                is_ru = is_ru_locale()
                pal = _M3Palette.resolve(context)

                host = FrameLayout(context)
                host.setLayoutParams(
                    ViewGroup.LayoutParams(
                        ViewGroup.LayoutParams.MATCH_PARENT,
                        ViewGroup.LayoutParams.WRAP_CONTENT,
                    )
                )
                host.setBackgroundColor(pal.surface)
                host.setPadding(_m3_dp(14), _m3_dp(10), _m3_dp(14), _m3_dp(10))

                card = LinearLayout(context)
                card.setOrientation(LinearLayout.VERTICAL)
                card.setBackground(_m3_shape(pal.surface_container, 24, 24, pal.outline_variant))
                card.setElevation(jfloat(0.0))
                card.setPadding(_m3_dp(16), _m3_dp(14), _m3_dp(16), _m3_dp(14))

                hdr = LinearLayout(context)
                hdr.setOrientation(LinearLayout.HORIZONTAL)
                hdr.setGravity(Gravity.CENTER_VERTICAL)

                title_tv = TextView(context)
                title_tv.setText("Предпросмотр" if is_ru else "Live Preview")
                title_tv.setTextSize(1, jfloat(13.0))
                title_tv.setTypeface(AndroidUtilities.bold())
                title_tv.setTextColor(pal.on_surface_variant)
                hdr.addView(title_tv, LinearLayout.LayoutParams(0, -2, jfloat(1.0)))

                badge_tv = TextView(context)
                badge_tv.setTextSize(1, jfloat(11.5))
                badge_tv.setTypeface(AndroidUtilities.bold())
                badge_tv.setTextColor(pal.on_secondary_container)
                badge_tv.setBackground(_m3_shape(pal.secondary_container, 999, 999, 0))
                badge_tv.setPadding(_m3_dp(10), _m3_dp(3), _m3_dp(10), _m3_dp(3))
                hdr.addView(badge_tv, LinearLayout.LayoutParams(-2, -2))

                lp_hdr = LinearLayout.LayoutParams(-1, -2)
                lp_hdr.bottomMargin = _m3_dp(10)
                card.addView(hdr, lp_hdr)

                bar, search_icon, hint_view, close_icon = plugin._build_preview_bar(context)
                bar_lp = LinearLayout.LayoutParams(-1, _m3_dp(48))
                bar_lp.bottomMargin = _m3_dp(12)
                card.addView(bar, bar_lp)

                btn_row = LinearLayout(context)
                btn_row.setOrientation(LinearLayout.HORIZONTAL)

                edit_btn = _m3_pill_button(
                    context,
                    "Настроить стиль" if is_ru else "Customize Style",
                    pal.primary_container,
                    pal.on_primary_container,
                    _m3_with_alpha(pal.on_primary_container, 0x24),
                    pad_h_dp=14,
                    pad_v_dp=9,
                    text_sp=13.0,
                    on_click=plugin._show_style_editor_sheet,
                )
                lp_eb = LinearLayout.LayoutParams(0, -2, jfloat(1.4))
                lp_eb.rightMargin = _m3_dp(8)
                btn_row.addView(edit_btn, lp_eb)

                reset_btn = _m3_pill_button(
                    context,
                    "Сбросить" if is_ru else "Reset",
                    pal.error_container,
                    pal.on_error_container,
                    _m3_with_alpha(pal.on_error_container, 0x24),
                    pad_h_dp=14,
                    pad_v_dp=9,
                    text_sp=13.0,
                    on_click=plugin._reset_panel_style,
                )
                btn_row.addView(reset_btn, LinearLayout.LayoutParams(0, -2, jfloat(1.0)))

                card.addView(btn_row, LinearLayout.LayoutParams(-1, -2))
                host.addView(card, FrameLayout.LayoutParams(-1, -2))

                plugin._style_preview_bar(bar, search_icon, hint_view, close_icon, radius_badge=badge_tv)
                ref = {
                    "bar_ref": WeakReference(bar).get,
                    "search": search_icon,
                    "hint": hint_view,
                    "close": close_icon,
                    "badge": badge_tv,
                    "title": title_tv,
                    "edit_btn": edit_btn,
                    "reset_btn": reset_btn,
                }
                host.setTag(ref)
                plugin._preview_refs.append(ref)
                return host

            def bind_view(view, item, divider, adapter, list_view):
                if view is None:
                    return
                ref = view.getTag()
                if isinstance(ref, dict):
                    bar = ref["bar_ref"]()
                    if bar is not None:
                        is_ru = is_ru_locale()
                        ref["hint"].setText("Поиск чатов" if is_ru else "Search chats")
                        if ref.get("title") is not None:
                            ref["title"].setText("Предпросмотр" if is_ru else "Live Preview")
                        if ref.get("edit_btn") is not None:
                            ref["edit_btn"].setText("Настроить стиль" if is_ru else "Customize Style")
                        if ref.get("reset_btn") is not None:
                            ref["reset_btn"].setText("Сбросить" if is_ru else "Reset")
                        plugin._style_preview_bar(
                            bar,
                            ref["search"],
                            ref["hint"],
                            ref["close"],
                            radius_badge=ref.get("badge"),
                        )

            self._preview_factory = SimpleSettingFactory(
                create_view,
                bind_view,
                is_clickable=False,
                is_shadow=False,
            )
        return Custom(factory=self._preview_factory.instance.java)

    def _pick_color(self, key, default_color):
        def handler(view=None):
            run_on_ui_thread(lambda: self._show_color_picker(key, default_color))
        return handler

    def _show_color_picker(self, key, default_color):
        picker = getattr(self, "_picker", None)
        if picker is not None:
            try:
                if bool(picker.isShowing()):
                    return
            except Exception:
                pass
            self._picker = None
            self._picker_refs = None
        try:
            from android.view import View
            from org.telegram.ui.Components.Paint import ColorPickerBottomSheet
            fragment = get_last_fragment()
            activity = fragment.getParentActivity() if fragment is not None else None
            if activity is None:
                return
            current_hex = self.get_setting(key, "")
            parsed = parse_color(current_hex)
            initial_int = parsed if parsed is not None else default_color

            sheet = ColorPickerBottomSheet(activity, fragment.getResourceProvider())
            pipette = _NoPipette()
            sink = _ColorSink(self, key, format_argb_hex(initial_int))
            refs = [pipette, sink]
            try:
                done_field = sheet.getClass().getDeclaredField("doneView")
                done_field.setAccessible(True)
                done_view = done_field.get(sheet)
                if done_view is not None:
                    done_click = _DoneClick(sink, sheet)
                    done_view.setOnClickListener(done_click)
                    refs.append(done_click)
            except Exception:
                pass
            sheet.setPipetteDelegate(pipette)
            sheet.setColor(int(initial_int))
            sheet.setColorListener(sink)
            self._picker = sheet
            self._picker_refs = tuple(refs)
            if fragment.showDialog(sheet) is None:
                self._dismiss_picker()
        except Exception:
            self._dismiss_picker()
            BulletinHelper.show_error("Не удалось открыть палитру" if is_ru_locale() else "Failed to open color picker")

    def _save_picked_color(self, key, hex_color):
        self._picker = None
        self._picker_refs = None
        self.set_setting(key, hex_color, reload_settings=True)
        self._on_style_change(hex_color)

    def _clear_picker(self):
        self._picker = None
        self._picker_refs = None

    def _dismiss_picker(self):
        sheet = getattr(self, "_picker", None)
        self._picker = None
        self._picker_refs = None
        if sheet is not None:
            try:
                sheet.setColorListener(None)
                sheet.dismiss()
            except Exception:
                pass

    def _reset_panel_style(self, view=None):
        for k in ("panel_bg_color", "panel_text_color", "panel_icon_color", "panel_radius"):
            self.set_setting(k, "", reload_settings=(k == "panel_radius"))
        self._on_style_change(None)
        BulletinHelper.show_info("Стиль панели сброшен" if is_ru_locale() else "Panel style reset")

    def create_settings(self):
        try:
            items = self._inner_create_settings()
        except Exception:
            items = []
        if hasattr(self, '_author_helper'):
            return self._author_helper.append_settings(items)
        return items

    def _inner_create_settings(self):
        is_ru = is_ru_locale()
        from org.telegram.ui.ActionBar import Theme
        default_bg = Theme.multAlpha(Theme.getColor(Theme.key_windowBackgroundWhiteBlackText), 0.08)
        default_text = Theme.getColor(Theme.key_windowBackgroundWhiteGrayText)

        bg_val = str(self.get_setting("panel_bg_color", "") or "").strip()
        text_val = str(self.get_setting("panel_text_color", "") or "").strip()
        icon_val = str(self.get_setting("panel_icon_color", "") or "").strip()
        default_label = "По умолчанию" if is_ru else "Default"

        return [
            Header(text="Search Bar" if not is_ru else "Строка поиска"),
            Text(
                text="Hide Search Bar" if not is_ru else "Скрыть строку поиска",
                icon="msg_customize",
                subtext="Open exteraGram settings" if not is_ru else "Открыть настройки exteraGram",
                on_click=self._open_internal("https://t.me/exteraSettings?s=hideDialogsSearchBar"),
            ),
            Selector(
                key="pin_mode",
                text="Pin Mode:" if not is_ru else "Закреплять:",
                default=0,
                items=[
                    "Main page only",
                    "Archive only",
                    "Everywhere (Main + Archive)",
                ] if not is_ru else [
                    "Только на главной",
                    "Только в архиве",
                    "Везде (главная+архив)",
                ],
                on_change=self._on_pin_mode_change,
            ),
            Divider(),
            Header(text="Stories" if not is_ru else "Истории"),
            Text(
                text="Hide Stories" if not is_ru else "Скрыть истории",
                icon="msg_customize",
                subtext="Open exteraGram settings" if not is_ru else "Открыть настройки exteraGram",
                on_click=self._open_internal("https://t.me/exteraSettings?s=hideStories"),
            ),
            Switch(
                key="collapse_stories",
                text="Collapse Stories" if not is_ru else "Свернуть истории",
                default=False,
                on_change=self._on_collapse_stories_change,
            ),
            Divider(),
            Header(text="Panel Customization" if not is_ru else "Кастомизация панели"),
            self._preview_item(),
            Text(
                text="Background Color" if not is_ru else "Цвет фона",
                icon="msg_colors",
                subtext=bg_val if bg_val else default_label,
                on_click=self._pick_color("panel_bg_color", default_bg),
            ),
            Text(
                text="Hint Text Color" if not is_ru else "Цвет подсказки",
                icon="msg_palette",
                subtext=text_val if text_val else default_label,
                on_click=self._pick_color("panel_text_color", default_text),
            ),
            Text(
                text="Icon Color" if not is_ru else "Цвет иконок",
                icon="msg_theme",
                subtext=icon_val if icon_val else (text_val if text_val else default_label),
                on_click=self._pick_color("panel_icon_color", default_text),
            ),
            Input(
                key="panel_radius",
                text="Corner Radius (dp)" if not is_ru else "Закругление углов (dp)",
                default="",
                subtext="Number, e.g.: 18 (empty = default)" if not is_ru else "Число, например: 18 (пусто = по умолчанию)",
                on_change=self._on_style_change,
            ),
            Text(
                text="Reset Panel Style" if not is_ru else "Сбросить стиль панели",
                icon="msg_reset",
                red=True,
                on_click=self._reset_panel_style,
            ),
        ]

    def on_plugin_unload(self):
        self._dismiss_picker()
        self._dismiss_style_sheet()
        factory = getattr(self, "_preview_factory", None)
        if factory is not None:
            try:
                factory.release()
            except Exception:
                pass
            self._preview_factory = None
        if hasattr(self, "_preview_refs") and self._preview_refs is not None:
            self._preview_refs.clear()
        scroll_hook = getattr(self, "_scroll_hook", None)
        if scroll_hook is not None:
            scroll_hook._last_instance = None
            scroll_hook._lm_to_activity.clear()
            scroll_hook._eligible_cache.clear()
            scroll_hook._field_cache.clear()
            scroll_hook._method_cache.clear()
        if hasattr(self, "_author_helper"):
            self._author_helper.on_unload()


from android.view import View as _AndroidView
from androidx.core.util import Consumer as _AndroidConsumer
from org.telegram.ui.Components.Paint import ColorPickerBottomSheet as _CPBS


class _DoneClick(dynamic_proxy(_AndroidView.OnClickListener)):
    def __init__(self, sink, sheet):
        super().__init__()
        self.sink = sink
        self.sheet = sheet

    def onClick(self, view):
        self.sink.confirmed = True
        self.sheet.dismiss()


class _ColorSink(dynamic_proxy(_AndroidConsumer)):
    def __init__(self, plugin, key, initial):
        super().__init__()
        self.plugin = plugin
        self.key = key
        self.initial = initial
        self.confirmed = False

    def accept(self, color):
        plugin = self.plugin
        self.plugin = None
        if plugin is not None:
            try:
                picked = format_argb_hex(int(color))
                if self.confirmed or picked != self.initial:
                    plugin._save_picked_color(self.key, picked)
                else:
                    plugin._clear_picker()
            except Exception:
                pass


class _NoPipette(dynamic_proxy(_CPBS.PipetteDelegate)):
    def onStartColorPipette(self):
        pass

    def onStopColorPipette(self):
        pass

    def getContainerView(self):
        return None

    def getSnapshotDrawingView(self):
        return None

    def onDrawImageOverCanvas(self, bitmap, canvas):
        pass

    def isPipetteVisible(self):
        return False

    def isPipetteAvailable(self):
        return False

    def onColorSelected(self, color):
        pass
