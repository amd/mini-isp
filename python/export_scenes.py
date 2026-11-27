# SPDX-FileCopyrightText: Copyright (c) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-FileCopyrightText: Copyright (c) 2026 Timor Knudsen (AMD)

# SPDX-License-Identifier: MIT

"""
Exports the test scenes as Mitsuba 3 XML files to mini_isp/scenes. Run it again after
changing a scene.

Every scene takes the same load-time parameters, see mini_isp.scenes.load_scene.
"""

import re
from math import cos, pi, radians, sin

import mitsuba as mi
import numpy as np
from mini_isp import colorchecker
from mini_isp.scenes import SCENE_DIR

T = mi.ScalarTransform4f


def parameter(name: str) -> dict:
    """Spectrum that is passed in when the scene is loaded."""
    return {"type": "irregular", "wavelengths": "$wavelengths", "values": f"${name}"}


def tabulated(wavelengths, values) -> dict:
    return {
        "type": "irregular",
        "wavelengths": ", ".join(f"{w:g}" for w in wavelengths),
        "values": ", ".join(f"{v:g}" for v in values),
    }


def diffuse(reflectance: float | dict) -> dict:
    if not isinstance(reflectance, dict):
        reflectance = {"type": "uniform", "value": reflectance}
    return {"type": "diffuse", "reflectance": reflectance}


def box(lower, upper, bsdf: dict, transform=None) -> dict:
    lower, upper = np.asarray(lower, float), np.asarray(upper, float)
    local = T().translate((lower + upper) / 2).scale((upper - lower) / 2)
    return {
        "type": "cube",
        "to_world": local if transform is None else transform @ local,
        "bsdf": bsdf,
    }


def camera(origin, target) -> dict:
    """Sensor with the film and sampler parameters that every scene shares."""
    return {
        "type": "perspective",
        "fov": 45,
        "fov_axis": "larger",
        "to_world": T().look_at(origin=origin, target=target, up=[0, 1, 0]),
        "sampler": {"type": "independent", "sample_count": 1000},
        "film": {
            "type": "specfilm",
            "width": 128,
            "height": 128,
            "rfilter": {"type": "box"},
            "component_format": "float32",
            # channels are ordered alphabetically by name
            "band1_red": parameter("srf_red"),
            "band2_green": parameter("srf_green"),
            "band3_blue": parameter("srf_blue"),
        },
    }


def color_checker(
    transform,
    patch_size: float = 0.040,
    gap: float = 0.006,
    board_thickness: float = 0.006,
    patch_relief: float = 0.001,
) -> dict:
    """
    A4-sized ColorChecker chart in the local frame of ``transform``.

    The chart lies in the local XY plane, patches facing +Z, centred on the origin.
    """
    width, height = colorchecker.A4_LONG_SIDE, colorchecker.A4_SHORT_SIDE
    shapes = {
        "chart_board": box(
            [-width / 2, -height / 2, -board_thickness],
            [width / 2, height / 2, 0],
            diffuse(0.03),
            transform,
        )
    }
    # pad to the camera's spectral range with the edge reflectances
    wavelengths = [375, *colorchecker.WAVELENGTHS, 740]
    centers = colorchecker.patch_centers(patch_size, gap)
    for index, ((x, y), (_name, r)) in enumerate(zip(centers, colorchecker.PATCHES)):
        shapes[f"patch_{index:02d}"] = box(
            [x - patch_size / 2, y - patch_size / 2, 0],
            [x + patch_size / 2, y + patch_size / 2, patch_relief],
            diffuse(tabulated(wavelengths, [r[0], *r, r[-1]])),
            transform,
        )
    return shapes


def siemens_star(transform, radius: float = 0.055, sectors: int = 16) -> dict:
    """Black sectors on a white disc in the local XY plane, facing +Z."""
    mesh = SCENE_DIR / "meshes" / "siemens_star.obj"
    lines = ["v 0 0 0"]
    lines += [
        f"v {cos(pi * k / sectors):.6f} {sin(pi * k / sectors):.6f} 0"
        for k in range(2 * sectors)
    ]
    lines += [f"f 1 {2 * i + 2} {2 * i + 3}" for i in range(sectors)]
    mesh.parent.mkdir(exist_ok=True)
    mesh.write_text("\n".join(lines) + "\n")
    return {
        "star_disc": {
            "type": "disk",
            "to_world": transform
            @ T().translate([0, 0, 0.002]).scale([radius, radius, 1]),
            "bsdf": diffuse(0.9),
        },
        "star_rim": {
            "type": "cylinder",
            "p0": list(transform @ mi.ScalarPoint3f(0, 0, 0)),
            "p1": list(transform @ mi.ScalarPoint3f(0, 0, 0.002)),
            "radius": radius,
            "bsdf": diffuse(0.9),
        },
        "star_sectors": {
            "type": "obj",
            "filename": str(mesh),
            "to_world": transform @ T().translate([0, 0, 0.0025]).scale(radius),
            "bsdf": {"type": "twosided", "material": diffuse(0.03)},
        },
    }


def booth() -> dict:
    """Light booth with test charts on the back wall and objects in front."""
    grey = diffuse(0.5)
    copper = {"type": "roughconductor", "material": "Cu", "alpha": 0.25}
    red = tabulated([375, 580, 620, 740], [0.05, 0.05, 0.7, 0.7])
    on_wall = T().rotate([0, 1, 0], 180)
    return {
        "sensor": camera(
            [0, 0.25, -0.68], [0, 0.25 - sin(radians(10)), -0.68 + cos(radians(10))]
        ),
        # Grey booth, 0.5 m wide and high, open towards the camera (-Z)
        "floor": box([-0.26, -0.01, -1], [0.26, 0, 0.01], grey),
        "back": box([-0.26, 0, 0], [0.26, 0.5, 0.01], grey),
        "left": box([-0.26, 0, -1], [-0.25, 0.5, 0], grey),
        "right": box([0.25, 0, -1], [0.26, 0.5, 0], grey),
        # Light panel as lid, facing down
        "light": {
            "type": "rectangle",
            "to_world": T()
            .translate([0, 0.5, -0.5])
            .rotate([1, 0, 0], 90)
            .scale([0.25, 0.5, 1]),
            "emitter": {"type": "area", "radiance": parameter("illuminant")},
        },
        # Charts on the back wall: A4 ColorChecker, Siemens star, slanted edge
        **color_checker(T().translate([-0.07, 0.205, -0.006]) @ on_wall),
        **siemens_star(T().translate([0.16, 0.255, 0]) @ on_wall),
        "slanted_edge": box(
            [-0.035, -0.035, 0],
            [0.035, 0.035, 0.002],
            diffuse(0.03),
            T().translate([0.16, 0.14, 0]) @ on_wall.rotate([0, 0, 1], 5),
        ),
        # Objects: polished and rough metal, matte grey, glass, saturated matte red
        "silver_sphere": {
            "type": "sphere",
            "center": [-0.18, 0.035, -0.08],
            "radius": 0.035,
            "bsdf": {"type": "conductor", "material": "Ag"},
        },
        "copper_cylinder": {
            "type": "cylinder",
            "p0": [-0.09, 0, -0.14],
            "p1": [-0.09, 0.08, -0.14],
            "radius": 0.03,
            "bsdf": copper,
        },
        "copper_cap": {
            "type": "disk",
            "to_world": T()
            .translate([-0.09, 0.08, -0.14])
            .rotate([1, 0, 0], -90)
            .scale([0.03, 0.03, 1]),
            "bsdf": copper,
        },
        "grey_sphere": {
            "type": "sphere",
            "center": [0, 0.035, -0.08],
            "radius": 0.035,
            "bsdf": diffuse(0.18),
        },
        "glass_sphere": {
            "type": "sphere",
            "center": [0.09, 0.035, -0.14],
            "radius": 0.035,
            "bsdf": {"type": "dielectric", "int_ior": "bk7", "ext_ior": "air"},
        },
        "red_cube": box(
            [-0.03, 0, -0.03],
            [0.03, 0.06, 0.03],
            diffuse(red),
            T().translate([0.18, 0, -0.08]).rotate([0, 1, 0], -30),
        ),
    }


SCENES = {"booth": booth}


def export(name: str, shapes: dict) -> None:
    scene = {"type": "scene", "integrator": {"type": "path", "max_depth": -1}, **shapes}
    config = mi.parser.ParserConfig(mi.variant())
    state = mi.parser.parse_dict(config, scene)
    mi.parser.transform_reorder(config, state)
    xml = mi.parser.write_string(state, add_section_headers=True)
    # ids allow looking shapes up after loading, e.g. the chart patches
    xml = re.sub(r'(<shape type="[^"]+") name=', r"\1 id=", xml)
    # file names relative to the scene directory
    xml = xml.replace(f"{SCENE_DIR}/", "")
    (SCENE_DIR / f"{name}.xml").write_text(xml)


if __name__ == "__main__":
    for scene_name, build in SCENES.items():
        export(scene_name, build())
