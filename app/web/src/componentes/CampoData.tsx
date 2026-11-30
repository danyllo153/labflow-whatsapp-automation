/**
 * Campos de data e de hora no modelo do Brasil, iguais em qualquer Windows (ver campoDataHora.ts).
 * Substituem <input type="date"> e <input type="time">: mesmas propriedades (value, min, max, required) e o mesmo
 * onChange(e => e.target.value), com o valor sempre em ISO (AAAA-MM-DD e HH:MM), como a API espera.
 */
import { useEffect, useRef, useState } from "react";
import { dataParaIso, horaParaIso, isoParaData, mascararData, mascararHora } from "./campoDataHora";

type Mudanca = { target: { value: string } };

interface Props {
  value: string;
  onChange: (e: Mudanca) => void;
  min?: string;
  max?: string;
  required?: boolean;
  disabled?: boolean;
  id?: string;
  "aria-label"?: string;
}

export function CampoData({ value, onChange, min, max, required, disabled, id, "aria-label": rotulo }: Props) {
  const [texto, setTexto] = useState(isoParaData(value));
  const entrada = useRef<HTMLInputElement>(null);
  const calendario = useRef<HTMLInputElement>(null);

  // Valor trocado de fora (limpar, carregar do servidor): atualiza o texto. Enquanto o que se digita já vale o mesmo, não mexe.
  useEffect(() => {
    setTexto((atual) => (dataParaIso(atual) === (value ?? "") ? atual : isoParaData(value)));
  }, [value]);

  const iso = dataParaIso(texto);
  const aviso = !texto
    ? ""
    : !iso
      ? "Digite a data como DD/MM/AAAA."
      : max && iso > max
        ? `A data não pode passar de ${isoParaData(max)}.`
        : min && iso < min
          ? `A data não pode ser antes de ${isoParaData(min)}.`
          : "";
  useEffect(() => {
    entrada.current?.setCustomValidity(aviso);
  }, [aviso]);

  const mudou = (bruto: string) => {
    const novo = mascararData(bruto);
    setTexto(novo);
    onChange({ target: { value: dataParaIso(novo) } });
  };

  return (
    <span className="campo-data">
      <input
        ref={entrada}
        id={id}
        type="text"
        inputMode="numeric"
        autoComplete="off"
        placeholder="DD/MM/AAAA"
        maxLength={10}
        required={required}
        disabled={disabled}
        aria-label={rotulo}
        value={texto}
        onChange={(e) => mudou(e.target.value)}
      />
      <button
        type="button"
        className="campo-data-calendario"
        aria-label="Abrir o calendário"
        disabled={disabled}
        onClick={() => {
          const c = calendario.current;
          if (!c) return;
          if (typeof c.showPicker === "function") {
            try {
              c.showPicker();
              return;
            } catch {
              /* sem calendário nativo: o campo de texto continua valendo */
            }
          }
          entrada.current?.focus();
        }}
      >
        <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <rect x="3.5" y="5" width="17" height="15.5" rx="2.5" />
          <path d="M3.5 10h17M8 3v4M16 3v4" />
        </svg>
      </button>
      {/* só serve para abrir o calendário; o valor que vale é o do campo de texto */}
      <input
        ref={calendario}
        type="date"
        className="campo-data-nativo"
        tabIndex={-1}
        aria-hidden="true"
        min={min}
        max={max}
        value={iso}
        onChange={(e) => {
          if (!e.target.value) return;
          setTexto(isoParaData(e.target.value));
          onChange({ target: { value: e.target.value } });
        }}
      />
    </span>
  );
}

export function CampoHora({ value, onChange, required, disabled, id, "aria-label": rotulo }: Omit<Props, "min" | "max">) {
  const [texto, setTexto] = useState(horaParaIso(value));
  const entrada = useRef<HTMLInputElement>(null);

  useEffect(() => {
    setTexto((atual) => (horaParaIso(atual) === horaParaIso(value ?? "") ? atual : horaParaIso(value)));
  }, [value]);

  useEffect(() => {
    entrada.current?.setCustomValidity(texto && !horaParaIso(texto) ? "Digite a hora como HH:MM (de 00:00 a 23:59)." : "");
  }, [texto]);

  return (
    <input
      ref={entrada}
      id={id}
      type="text"
      inputMode="numeric"
      autoComplete="off"
      placeholder="HH:MM"
      maxLength={5}
      required={required}
      disabled={disabled}
      aria-label={rotulo}
      value={texto}
      onChange={(e) => {
        const novo = mascararHora(e.target.value);
        setTexto(novo);
        onChange({ target: { value: horaParaIso(novo) } });
      }}
    />
  );
}
