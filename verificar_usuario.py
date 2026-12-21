"""Check usado pelo PowerShell para não depender de aspas aninhadas."""
import os
import sys

def main():
    if not hasattr(os,"getuid"):
        print("Verificação deve rodar em container Linux.",file=sys.stderr)
        return 2
    if os.getuid()==0:
        print("ERRO: container executado como root.",file=sys.stderr)
        return 1
    print("Usuario nao root")
    return 0

if __name__=="__main__":
    raise SystemExit(main())
