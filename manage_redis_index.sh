#!/bin/bash

# manage_redis_index.sh
# Script de conveniência para gerenciar o índice Redis Vector Store

set -e

echo "🔧 Gerenciador do Índice Redis - Clínica LS"
echo "==========================================="

case "${1:-}" in
  "recreate"|"rebuild")
    echo "🔄 Recriando índice Redis..."
    docker exec clara_worker_service python -c "
from app.bot.logic import recreate_redis_index
import sys
if recreate_redis_index():
    print('✅ Índice recriado com sucesso!')
    sys.exit(0)
else:
    print('❌ Erro ao recriar índice')
    sys.exit(1)
"
    echo "✅ Recriação concluída!"
    ;;

  "check")
    echo "🔍 Verificando status do índice..."
    docker exec redis_cache redis-cli FT.INFO clinica_ls || echo "❌ Índice não encontrado!"
    ;;

  "load")
    echo "📄 Carregando dados integrados..."
    docker exec clara_worker_service python -c "
from app.bot.logic import recreate_redis_index
if recreate_redis_index():
    print('✅ Dados carregados com sucesso!')
else:
    print('❌ Erro ao carregar dados')
    exit(1)
"
    echo "✅ Carregamento concluído!"
    ;;

  "shell")
    echo "🐚 Abrindo shell no container do worker..."
    docker exec -it clara_worker_service bash
    ;;

  "logs")
    echo "📝 Visualizando logs do worker..."
    docker logs -f clara_worker_service
    ;;

  "restart")
    echo "🔄 Reiniciando serviços..."
    docker-compose -f docker-compose-nginx.yml restart clara-worker clara-api
    echo "✅ Serviços reiniciados!"
    ;;

  "clean")
    echo "🧹 Limpando índice Redis..."
    docker exec redis_cache redis-cli FT.DROPINDEX clinica_ls DD || echo "Índice já não existia"
    echo "✅ Índice removido!"
    ;;

  *)
    echo "Uso: $0 {recreate|check|load|shell|logs|restart|clean}"
    echo ""
    echo "Comandos disponíveis:"
    echo "  recreate  - Recria completamente o índice Redis"
    echo "  check     - Verifica se o índice existe"
    echo "  load      - Carrega dados do PDF para o índice"
    echo "  shell     - Abre shell no container do worker"
    echo "  logs      - Mostra logs do worker em tempo real"
    echo "  restart   - Reinicia o serviço worker"
    echo "  clean     - Remove o índice existente"
    echo ""
    echo "Exemplos:"
    echo "  $0 recreate  # Para resolver o erro 'No such index'"
    echo "  $0 check     # Para verificar se está funcionando"
    echo "  $0 logs      # Para monitorar o sistema"
    exit 1
    ;;
esac
