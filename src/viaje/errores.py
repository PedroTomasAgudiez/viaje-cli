"""Errores de la aplicación y su correspondencia con códigos de salida."""

from __future__ import annotations


class ViajeError(Exception):
    """Error controlado con código de salida y lista de detalles."""

    codigo = 1

    def __init__(
        self,
        mensaje: str,
        *,
        errores: list[dict[str, str | None]] | None = None,
        avisos: list[str] | None = None,
    ) -> None:
        super().__init__(mensaje)
        self.mensaje = mensaje
        self.errores = errores or [{"campo": None, "mensaje": mensaje}]
        self.avisos = avisos or []


class ErrorUso(ViajeError):
    """Argumentos o combinación de opciones no válidos."""

    codigo = 2


class ErrorValidacion(ViajeError):
    """El archivo de viaje no cumple el esquema."""

    codigo = 2

    def __init__(self, errores: list[dict[str, str | None]], mensaje: str | None = None) -> None:
        if mensaje is None:
            n = len(errores)
            mensaje = (
                "El archivo de viaje tiene un error de validación."
                if n == 1
                else f"El archivo de viaje tiene {n} errores de validación."
            )
        super().__init__(mensaje, errores=errores)


class ErrorServicio(ViajeError):
    """Fallo de un servicio externo o del entorno necesario para completar la tarea."""

    codigo = 3


class ErrorSinRed(ErrorServicio):
    """Se intentó una petición externa con el modo sin conexión activado."""

    def __init__(self, mensaje: str = "Petición cancelada: modo sin conexión (--sin-red).") -> None:
        super().__init__(mensaje)
