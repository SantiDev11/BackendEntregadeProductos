# T23 (pedido del frontend): al cambiar los permisos de un rol (PUT /roles/{id}/permisos), lo agregado y lo quitado
# también se aplica a los usuarios que ya tienen ese rol, sin tocar los permisos que se les ajustaron aparte.
# /me y los guards leen la base en cada petición: el mismo token ve el cambio de inmediato.
from conftest import SessionLocal, entrar
from test_t7_aislamiento import CLAVE, m  # noqa: F401  (m es el fixture)

from app.modulos import Permiso


def pid(*nombres):
    with SessionLocal() as s:
        ids = {p.nombre: p.id for p in s.query(Permiso).filter(Permiso.nombre.in_(nombres))}
    return [ids[n] for n in nombres]


def permisos(m, usuario_id):
    r = m.pedir("admin", "GET", f"/usuarios/{usuario_id}/permisos")
    assert r.status_code == 200, r.text
    return {p["nombre"] for p in r.json()["data"]}


def plantilla(m, rol, *nombres):
    r = m.pedir("admin", "PUT", f"/roles/{rol}/permisos", {"permisos_ids": pid(*nombres)})
    assert r.status_code == 200, r.text
    assert {p["nombre"] for p in r.json()["permisos"]} == set(nombres)


def supervisores(m):
    """Rol propio con tipos_view y bodegas_view. s1 tiene además estadisticas_view aparte; a s2 le quitaron bodegas_view
    aparte y está inactivo."""
    rol = m.crear("/roles", "admin", {"nombre": "Supervisor"})
    plantilla(m, rol, "tipos_view", "bodegas_view")
    s1 = m.crear("/usuarios", "admin", {"nombre": "S1", "correo": "s1@t.com", "contrasena": CLAVE, "rol_id": rol})
    s2 = m.crear("/usuarios", "admin", {"nombre": "S2", "correo": "s2@t.com", "contrasena": CLAVE, "rol_id": rol})
    assert m.pedir("admin", "POST", f"/usuarios/{s1}/permisos/{pid('estadisticas_view')[0]}").status_code in (200, 201)
    assert m.pedir("admin", "DELETE", f"/usuarios/{s2}/permisos/{pid('bodegas_view')[0]}").status_code == 204
    assert m.pedir("admin", "PATCH", f"/usuarios/{s2}/estado", {"estado": False}).status_code == 200
    assert permisos(m, s1) == {"tipos_view", "bodegas_view", "estadisticas_view"}
    assert permisos(m, s2) == {"tipos_view"}
    return rol, s1, s2


def test_lo_agregado_al_rol_les_llega_a_sus_usuarios(m):
    rol, s1, s2 = supervisores(m)
    plantilla(m, rol, "tipos_view", "bodegas_view", "facturas_view", "estadisticas_view")
    assert permisos(m, s1) == {"tipos_view", "bodegas_view", "estadisticas_view", "facturas_view"}  # sin duplicar
    assert permisos(m, s2) == {"tipos_view", "facturas_view", "estadisticas_view"}  # inactivo también; bodegas_view sigue fuera


def test_lo_quitado_al_rol_se_les_quita_y_conservan_lo_extra(m):
    rol, s1, s2 = supervisores(m)
    plantilla(m, rol, "bodegas_view")
    assert permisos(m, s1) == {"bodegas_view", "estadisticas_view"}  # el extra que le dieron aparte se queda
    assert permisos(m, s2) == set()


def test_agregar_y_quitar_a_la_vez_y_lista_vacia(m):
    rol, s1, s2 = supervisores(m)
    plantilla(m, rol, "tipos_view", "tipos_create")
    assert permisos(m, s1) == {"tipos_view", "tipos_create", "estadisticas_view"}
    assert permisos(m, s2) == {"tipos_view", "tipos_create"}
    plantilla(m, rol)  # []
    assert permisos(m, s1) == {"estadisticas_view"}
    assert permisos(m, s2) == set()


def test_los_usuarios_de_otros_roles_no_cambian(m):
    rol, _, _ = supervisores(m)
    otros = {u: permisos(m, m.id[f"usuario {u}"]) for u in ("X", "bX", "c1")}
    plantilla(m, rol, "usuarios_view")
    assert {u: permisos(m, m.id[f"usuario {u}"]) for u in ("X", "bX", "c1")} == otros


def test_si_un_id_no_existe_no_cambia_nada_ni_en_los_usuarios(m):
    rol, s1, s2 = supervisores(m)
    r = m.pedir("admin", "PUT", f"/roles/{rol}/permisos", {"permisos_ids": pid("facturas_view") + [999999]})
    assert r.status_code == 400
    assert permisos(m, s1) == {"tipos_view", "bodegas_view", "estadisticas_view"}
    assert permisos(m, s2) == {"tipos_view"}


def test_me_y_los_guards_ven_el_cambio_con_el_mismo_token(m):
    rol, s1, _ = supervisores(m)
    token = entrar(m.api, "s1@t.com", CLAVE)
    assert m.api.get("/facturas", headers=token).status_code == 403
    assert m.api.get("/tipos", headers=token).status_code == 200

    plantilla(m, rol, "bodegas_view", "facturas_view")
    me = m.api.get("/me", headers=token)
    assert me.status_code == 200
    assert {p["nombre"] for p in me.json()["permisos"]} == {"bodegas_view", "facturas_view", "estadisticas_view"}
    assert m.api.get("/facturas", headers=token).status_code == 200  # agregado: ya entra
    assert m.api.get("/tipos", headers=token).status_code == 403  # quitado: ya no entra
