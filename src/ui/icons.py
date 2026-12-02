"""Procedural 3D-styled glossy icons and Windows .ico generator for FoobarLite."""

from __future__ import annotations

import struct
import sys
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QIcon,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QRadialGradient,
)


def resource_path(relative: str) -> Path:
    """Resolve bundled asset path both in source mode and PyInstaller --onedir mode."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
    return base / relative


def _new_canvas(size: int) -> QImage:
    img = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    return img


def _draw_3d_orb(
    p: QPainter,
    size: int,
    top_color: str,
    mid_color: str,
    bot_color: str,
    squircle: bool = False,
) -> QRectF:
    """Draw a 3D shaded orb or rounded squircle with drop shadow, rim bevel, and glass shine."""
    margin = size * 0.08
    shadow_offset = size * 0.035
    body = QRectF(margin, margin - shadow_offset * 0.4, size - 2 * margin, size - 2 * margin)
    shadow_rect = body.translated(0, shadow_offset)
    radius = size * (0.24 if squircle else 0.42)

    # 1. Soft drop shadow
    p.setPen(Qt.PenStyle.NoPen)
    shadow_grad = QRadialGradient(
        shadow_rect.center(), shadow_rect.width() * 0.56
    )
    shadow_grad.setColorAt(0.0, QColor(10, 14, 28, 125))
    shadow_grad.setColorAt(0.75, QColor(10, 14, 28, 55))
    shadow_grad.setColorAt(1.0, QColor(10, 14, 28, 0))
    p.setBrush(shadow_grad)
    p.drawRoundedRect(shadow_rect.adjusted(-2, -1, 2, 3), radius, radius)

    # 2. Main 3D gradient body
    grad = QLinearGradient(body.topLeft(), body.bottomRight())
    grad.setColorAt(0.0, QColor(top_color))
    grad.setColorAt(0.52, QColor(mid_color))
    grad.setColorAt(1.0, QColor(bot_color))
    p.setBrush(grad)
    p.drawRoundedRect(body, radius, radius)

    # 3. Bottom-right ambient inner glow for 3D depth
    inner_glow = QRadialGradient(
        QPointF(body.center().x(), body.bottom() - body.height() * 0.15),
        body.width() * 0.55,
    )
    c_glow = QColor(top_color).lighter(125)
    c_glow.setAlpha(70)
    inner_glow.setColorAt(0.0, c_glow)
    inner_glow.setColorAt(1.0, QColor(255, 255, 255, 0))
    p.setBrush(inner_glow)
    p.drawRoundedRect(body, radius, radius)

    # 4. Top glossy specular highlight
    shine_rect = QRectF(
        body.left() + body.width() * 0.08,
        body.top() + body.height() * 0.05,
        body.width() * 0.84,
        body.height() * 0.46,
    )
    shine_grad = QLinearGradient(shine_rect.topLeft(), shine_rect.bottomLeft())
    shine_grad.setColorAt(0.0, QColor(255, 255, 255, 145))
    shine_grad.setColorAt(0.6, QColor(255, 255, 255, 32))
    shine_grad.setColorAt(1.0, QColor(255, 255, 255, 0))
    p.setBrush(shine_grad)
    p.drawRoundedRect(shine_rect, radius * 0.82, radius * 0.82)

    # 5. 3D bevel rim border
    rim_grad = QLinearGradient(body.topLeft(), body.bottomRight())
    rim_grad.setColorAt(0.0, QColor(255, 255, 255, 175))
    rim_grad.setColorAt(0.5, QColor(255, 255, 255, 45))
    rim_grad.setColorAt(1.0, QColor(0, 0, 0, 110))
    pen = QPen(rim_grad, max(1.5, size * 0.024))
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(body, radius, radius)
    p.setPen(Qt.PenStyle.NoPen)

    return body


def _draw_glyph_with_shadow(p: QPainter, path: QPainterPath, size: int) -> None:
    """Render an inner white-pearl 3D glyph with subtle drop shadow."""
    offset = max(1.2, size * 0.025)
    p.save()
    p.translate(0, offset)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(8, 12, 24, 115))
    p.drawPath(path)
    p.restore()

    bounds = path.boundingRect()
    glyph_grad = QLinearGradient(bounds.topLeft(), bounds.bottomLeft())
    glyph_grad.setColorAt(0.0, QColor("#FFFFFF"))
    glyph_grad.setColorAt(0.7, QColor("#F1F5F9"))
    glyph_grad.setColorAt(1.0, QColor("#CBD5E1"))
    p.setPen(QPen(QColor(255, 255, 255, 210), max(0.8, size * 0.01)))
    p.setBrush(glyph_grad)
    p.drawPath(path)


def create_app_icon_image(size: int = 256) -> QImage:
    """Render a colorful 3D musical note badge icon for Windows taskbar & title bar."""
    img = _new_canvas(size)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    body = _draw_3d_orb(p, size, "#8B5CF6", "#3B82F6", "#06B6D4", squircle=True)

    # Subtle glowing halo behind note
    halo = QRadialGradient(body.center(), body.width() * 0.42)
    halo.setColorAt(0.0, QColor(255, 210, 120, 95))
    halo.setColorAt(1.0, QColor(255, 210, 120, 0))
    p.setBrush(halo)
    p.drawEllipse(body.center(), body.width() * 0.40, body.height() * 0.40)

    # Build 3D beamed eighth-note (♫) geometry
    cx = body.center().x()
    cy = body.center().y()
    s = body.width()

    left_head = QPointF(cx - s * 0.16, cy + s * 0.16)
    right_head = QPointF(cx + s * 0.14, cy + s * 0.11)
    rx, ry = s * 0.115, s * 0.088

    stem_w = s * 0.058
    left_stem_x = left_head.x() + rx - stem_w * 0.85
    right_stem_x = right_head.x() + rx - stem_w * 0.85
    left_top_y = cy - s * 0.22
    right_top_y = cy - s * 0.28
    beam_h = s * 0.095

    note_path = QPainterPath()
    note_path.setFillRule(Qt.FillRule.WindingFill)

    # Left & right tilted note heads
    for hc in (left_head, right_head):
        head_sub = QPainterPath()
        head_sub.addEllipse(QRectF(-rx, -ry, rx * 2, ry * 2))
        from PySide6.QtGui import QTransform

        tr = QTransform()
        tr.translate(hc.x(), hc.y())
        tr.rotate(-22)
        note_path.addPath(tr.map(head_sub))

    # Stems
    note_path.addRoundedRect(
        QRectF(left_stem_x, left_top_y, stem_w, left_head.y() - left_top_y),
        stem_w * 0.35,
        stem_w * 0.35,
    )
    note_path.addRoundedRect(
        QRectF(right_stem_x, right_top_y, stem_w, right_head.y() - right_top_y),
        stem_w * 0.35,
        stem_w * 0.35,
    )

    # Slanted top beam
    beam_poly = QPolygonF(
        [
            QPointF(left_stem_x, left_top_y),
            QPointF(right_stem_x + stem_w, right_top_y),
            QPointF(right_stem_x + stem_w, right_top_y + beam_h),
            QPointF(left_stem_x, left_top_y + beam_h),
        ]
    )
    note_path.addPolygon(beam_poly)
    note_path = note_path.simplified()

    # Note 3D cast shadow
    p.save()
    p.translate(s * 0.02, s * 0.038)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(12, 16, 40, 145))
    p.drawPath(note_path)
    p.restore()

    # Vibrant warm 3D gold-coral-amber gradient for the musical note
    note_grad = QLinearGradient(
        QPointF(cx - s * 0.2, cy - s * 0.3),
        QPointF(cx + s * 0.2, cy + s * 0.28),
    )
    note_grad.setColorAt(0.0, QColor("#FFFBEB"))
    note_grad.setColorAt(0.28, QColor("#FDE047"))
    note_grad.setColorAt(0.68, QColor("#FB923C"))
    note_grad.setColorAt(1.0, QColor("#F43F5E"))

    p.setBrush(note_grad)
    p.setPen(QPen(QColor(255, 255, 255, 200), max(1.0, size * 0.012)))
    p.drawPath(note_path)

    # Specular 3D hotspots on both note heads
    p.setPen(Qt.PenStyle.NoPen)
    for hc in (left_head, right_head):
        spec = QRadialGradient(
            QPointF(hc.x() - rx * 0.32, hc.y() - ry * 0.32), rx * 0.75
        )
        spec.setColorAt(0.0, QColor(255, 255, 255, 210))
        spec.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.setBrush(spec)
        p.drawEllipse(hc, rx * 0.72, ry * 0.58)

    p.end()
    return img


def create_app_icon() -> QIcon:
    """Build a multi-resolution QIcon for window title bar and taskbar."""
    ico_file = resource_path("assets/app_icon.ico")
    if ico_file.is_file():
        return QIcon(str(ico_file))
    icon = QIcon()
    for sz in (16, 24, 32, 48, 64, 128, 256):
        icon.addPixmap(QPixmap.fromImage(create_app_icon_image(sz)))
    return icon


def save_windows_ico(dest: str | Path) -> Path:
    """Generate a standard multi-resolution Windows .ico file (DIB + 256px PNG)."""
    out_path = Path(dest)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sizes = (16, 24, 32, 48, 64, 128, 256)

    payloads: list[tuple[int, bytes]] = []
    for sz in sizes:
        img = create_app_icon_image(sz).convertToFormat(QImage.Format.Format_RGBA8888)
        if sz == 256:
            buf = QBuffer()
            buf.open(QIODevice.OpenModeFlag.WriteOnly)
            img.save(buf, "PNG")
            payloads.append((sz, bytes(buf.data())))
        else:
            # 32-bit BGRA bottom-up DIB + 1-bit AND mask for full Win32 compatibility
            bgra_img = img.convertToFormat(QImage.Format.Format_ARGB32)
            ptr = bgra_img.constBits()
            stride = bgra_img.bytesPerLine()
            xor_rows = [bytes(ptr[y * stride : y * stride + sz * 4]) for y in range(sz - 1, -1, -1)]
            xor_data = b"".join(xor_rows)
            mask_row_bytes = ((sz + 31) // 32) * 4
            and_data = b"\x00" * (mask_row_bytes * sz)
            bih = struct.pack(
                "<IIIHHIIIIII",
                40,
                sz,
                sz * 2,
                1,
                32,
                0,
                len(xor_data) + len(and_data),
                0,
                0,
                0,
                0,
            )
            payloads.append((sz, bih + xor_data + and_data))

    header = struct.pack("<HHH", 0, 1, len(payloads))
    offset = 6 + 16 * len(payloads)
    entries = []
    blobs = []
    for sz, data in payloads:
        dim = 0 if sz == 256 else sz
        entries.append(struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(data), offset))
        blobs.append(data)
        offset += len(data)

    out_path.write_bytes(header + b"".join(entries) + b"".join(blobs))
    return out_path


# --- 3D UI Action Icons ---

def _make_qicon(draw_fn) -> QIcon:
    icon = QIcon()
    for sz in (24, 32, 48, 64):
        img = _new_canvas(sz)
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        draw_fn(p, sz)
        p.end()
        icon.addPixmap(QPixmap.fromImage(img))
    return icon


def icon_play() -> QIcon:
    def _draw(p: QPainter, sz: int) -> None:
        b = _draw_3d_orb(p, sz, "#34D399", "#10B981", "#047857")
        cx, cy, r = b.center().x(), b.center().y(), b.width() * 0.24
        path = QPainterPath()
        path.moveTo(cx - r * 0.65, cy - r * 0.88)
        path.lineTo(cx + r * 0.95, cy)
        path.lineTo(cx - r * 0.65, cy + r * 0.88)
        path.closeSubpath()
        _draw_glyph_with_shadow(p, path, sz)

    return _make_qicon(_draw)


def icon_pause() -> QIcon:
    def _draw(p: QPainter, sz: int) -> None:
        b = _draw_3d_orb(p, sz, "#FDE047", "#F59E0B", "#B45309")
        cx, cy = b.center().x(), b.center().y()
        w, h, gap = b.width() * 0.12, b.height() * 0.42, b.width() * 0.08
        path = QPainterPath()
        path.addRoundedRect(QRectF(cx - gap - w, cy - h / 2, w, h), w * 0.3, w * 0.3)
        path.addRoundedRect(QRectF(cx + gap, cy - h / 2, w, h), w * 0.3, w * 0.3)
        _draw_glyph_with_shadow(p, path, sz)

    return _make_qicon(_draw)


def icon_stop() -> QIcon:
    def _draw(p: QPainter, sz: int) -> None:
        b = _draw_3d_orb(p, sz, "#FDA4AF", "#F43F5E", "#BE123C")
        cx, cy, s = b.center().x(), b.center().y(), b.width() * 0.38
        path = QPainterPath()
        path.addRoundedRect(QRectF(cx - s / 2, cy - s / 2, s, s), s * 0.18, s * 0.18)
        _draw_glyph_with_shadow(p, path, sz)

    return _make_qicon(_draw)


def icon_previous() -> QIcon:
    def _draw(p: QPainter, sz: int) -> None:
        b = _draw_3d_orb(p, sz, "#93C5FD", "#3B82F6", "#1D4ED8")
        cx, cy = b.center().x(), b.center().y()
        h = b.height() * 0.40
        bar_w = b.width() * 0.085
        path = QPainterPath()
        path.addRoundedRect(
            QRectF(cx - b.width() * 0.22, cy - h / 2, bar_w, h), bar_w * 0.3, bar_w * 0.3
        )
        tri = QPolygonF(
            [
                QPointF(cx - b.width() * 0.10, cy),
                QPointF(cx + b.width() * 0.21, cy - h / 2),
                QPointF(cx + b.width() * 0.21, cy + h / 2),
            ]
        )
        path.addPolygon(tri)
        _draw_glyph_with_shadow(p, path, sz)

    return _make_qicon(_draw)


def icon_next() -> QIcon:
    def _draw(p: QPainter, sz: int) -> None:
        b = _draw_3d_orb(p, sz, "#93C5FD", "#3B82F6", "#1D4ED8")
        cx, cy = b.center().x(), b.center().y()
        h = b.height() * 0.40
        bar_w = b.width() * 0.085
        path = QPainterPath()
        tri = QPolygonF(
            [
                QPointF(cx + b.width() * 0.10, cy),
                QPointF(cx - b.width() * 0.21, cy - h / 2),
                QPointF(cx - b.width() * 0.21, cy + h / 2),
            ]
        )
        path.addPolygon(tri)
        path.addRoundedRect(
            QRectF(cx + b.width() * 0.135, cy - h / 2, bar_w, h), bar_w * 0.3, bar_w * 0.3
        )
        _draw_glyph_with_shadow(p, path, sz)

    return _make_qicon(_draw)


def icon_volume(muted: bool = False) -> QIcon:
    def _draw(p: QPainter, sz: int) -> None:
        if muted:
            b = _draw_3d_orb(p, sz, "#CBD5E1", "#64748B", "#334155")
        else:
            b = _draw_3d_orb(p, sz, "#67E8F9", "#0EA5E9", "#0369A1")
        cx, cy, w = b.center().x(), b.center().y(), b.width()
        path = QPainterPath()
        cone = QPolygonF(
            [
                QPointF(cx - w * 0.22, cy - w * 0.09),
                QPointF(cx - w * 0.11, cy - w * 0.09),
                QPointF(cx + w * 0.03, cy - w * 0.21),
                QPointF(cx + w * 0.03, cy + w * 0.21),
                QPointF(cx - w * 0.11, cy + w * 0.09),
                QPointF(cx - w * 0.22, cy + w * 0.09),
            ]
        )
        path.addPolygon(cone)
        _draw_glyph_with_shadow(p, path, sz)

        pen_w = max(1.6, sz * 0.055)
        if muted:
            p.setPen(QPen(QColor("#FDA4AF"), pen_w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            x1, x2 = cx + w * 0.09, cx + w * 0.23
            y1, y2 = cy - w * 0.09, cy + w * 0.09
            p.drawLine(QPointF(x1, y1), QPointF(x2, y2))
            p.drawLine(QPointF(x2, y1), QPointF(x1, y2))
        else:
            p.setPen(QPen(QColor("#FFFFFF"), pen_w * 0.85, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            arc1 = QRectF(cx - w * 0.02, cy - w * 0.14, w * 0.20, w * 0.28)
            arc2 = QRectF(cx + w * 0.02, cy - w * 0.22, w * 0.27, w * 0.44)
            p.drawArc(arc1, -45 * 16, 90 * 16)
            p.drawArc(arc2, -45 * 16, 90 * 16)

    return _make_qicon(_draw)


def icon_add_playlist() -> QIcon:
    def _draw(p: QPainter, sz: int) -> None:
        b = _draw_3d_orb(p, sz, "#C4B5FD", "#8B5CF6", "#5B21B6", squircle=True)
        cx, cy = b.center().x(), b.center().y()
        arm, thick = b.width() * 0.23, b.width() * 0.10
        path = QPainterPath()
        path.setFillRule(Qt.FillRule.WindingFill)
        path.addRoundedRect(QRectF(cx - arm, cy - thick / 2, arm * 2, thick), thick * 0.4, thick * 0.4)
        path.addRoundedRect(QRectF(cx - thick / 2, cy - arm, thick, arm * 2), thick * 0.4, thick * 0.4)
        path = path.simplified()
        _draw_glyph_with_shadow(p, path, sz)

    return _make_qicon(_draw)


def icon_folder() -> QIcon:
    def _draw(p: QPainter, sz: int) -> None:
        b = _draw_3d_orb(p, sz, "#FDE68A", "#F59E0B", "#D97706", squircle=True)
        cx, cy, w = b.center().x(), b.center().y(), b.width()
        path = QPainterPath()
        path.moveTo(cx - w * 0.24, cy - w * 0.16)
        path.lineTo(cx - w * 0.06, cy - w * 0.16)
        path.lineTo(cx + w * 0.01, cy - w * 0.10)
        path.lineTo(cx + w * 0.24, cy - w * 0.10)
        path.lineTo(cx + w * 0.24, cy + w * 0.18)
        path.lineTo(cx - w * 0.24, cy + w * 0.18)
        path.closeSubpath()
        _draw_glyph_with_shadow(p, path, sz)

    return _make_qicon(_draw)


def icon_music_file() -> QIcon:
    return create_app_icon()


def create_default_cover_pixmap(size: int = 200) -> QPixmap:
    """Render a 3D vinyl disc + colorful center note emblem for tracks without cover art."""
    img = _new_canvas(size)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    # Rounded backdrop card
    card = QRectF(4, 4, size - 8, size - 8)
    bg = QLinearGradient(card.topLeft(), card.bottomRight())
    bg.setColorAt(0.0, QColor("#1E293B"))
    bg.setColorAt(1.0, QColor("#0F172A"))
    p.setPen(QPen(QColor(148, 163, 184, 70), 1.5))
    p.setBrush(bg)
    p.drawRoundedRect(card, 14, 14)

    center = card.center()
    disc_r = size * 0.39

    # Disc drop shadow
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(0, 0, 0, 120))
    p.drawEllipse(QPointF(center.x(), center.y() + 4), disc_r, disc_r)

    # Vinyl body with diagonal sheen
    vinyl_grad = QLinearGradient(
        QPointF(center.x() - disc_r, center.y() - disc_r),
        QPointF(center.x() + disc_r, center.y() + disc_r),
    )
    vinyl_grad.setColorAt(0.0, QColor("#334155"))
    vinyl_grad.setColorAt(0.32, QColor("#0F172A"))
    vinyl_grad.setColorAt(0.5, QColor("#475569"))
    vinyl_grad.setColorAt(0.68, QColor("#0F172A"))
    vinyl_grad.setColorAt(1.0, QColor("#1E293B"))
    p.setBrush(vinyl_grad)
    p.setPen(QPen(QColor(255, 255, 255, 45), 1.2))
    p.drawEllipse(center, disc_r, disc_r)

    # Vinyl grooves
    p.setBrush(Qt.BrushStyle.NoBrush)
    for frac in (0.86, 0.74, 0.62):
        p.setPen(QPen(QColor(255, 255, 255, 22), 1.0))
        p.drawEllipse(center, disc_r * frac, disc_r * frac)

    # Center 3D musical note badge
    badge_size = int(disc_r * 0.96)
    badge_img = create_app_icon_image(badge_size)
    p.drawImage(
        QPointF(center.x() - badge_size / 2, center.y() - badge_size / 2),
        badge_img,
    )

    p.end()
    return QPixmap.fromImage(img)
