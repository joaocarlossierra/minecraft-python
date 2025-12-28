from __future__ import division

import sys
import math
import random
import time
import base64
import io

from collections import deque
import pyglet
from pyglet import image
from pyglet.gl import *
from pyglet.graphics import TextureGroup
from pyglet.window import key, mouse

TICKS_PER_SEC = 20

# Size of sectors used to ease block loading.
SECTOR_SIZE = 16

WALKING_SPEED = 5
FLYING_SPEED = 8

GRAVITY = 9.82
MAX_JUMP_HEIGHT = 1.2522 # About the height of a block.
# To derive the formula for calculating jump speed, first solve
#    v_t = v_0 + a * t
# for the time at which you achieve maximum height, where a is the acceleration
# due to gravity and v_t = 0. This gives:
#    t = - v_0 / a
# Use t and the desired MAX_JUMP_HEIGHT to solve for v_0 (jump speed) in
#    s = s_0 + v_0 * t + (a * t^2) / 2
JUMP_SPEED = math.sqrt(2 * GRAVITY * MAX_JUMP_HEIGHT)
TERMINAL_VELOCITY = 50

PLAYER_HEIGHT = 1.85


if sys.version_info[0] >= 3:
    xrange = range

def cube_vertices(x, y, z, n):
    """ Return the vertices of the cube at position x, y, z with size 2*n.

    """
    return [
        x-n,y+n,z-n, x-n,y+n,z+n, x+n,y+n,z+n, x+n,y+n,z-n,  # top
        x-n,y-n,z-n, x+n,y-n,z-n, x+n,y-n,z+n, x-n,y-n,z+n,  # bottom
        x-n,y-n,z-n, x-n,y-n,z+n, x-n,y+n,z+n, x-n,y+n,z-n,  # left
        x+n,y-n,z+n, x+n,y-n,z-n, x+n,y+n,z-n, x+n,y+n,z+n,  # right
        x-n,y-n,z+n, x+n,y-n,z+n, x+n,y+n,z+n, x-n,y+n,z+n,  # front
        x+n,y-n,z-n, x-n,y-n,z-n, x-n,y+n,z-n, x+n,y+n,z-n,  # back
    ]


def tex_coord(x, y, n=8):
    """ Return the bounding vertices of the texture square.

    """
    m = 1.0 / n
    dx = x * m
    dy = y * m
    return dx, dy, dx + m, dy, dx + m, dy + m, dx, dy + m


def tex_coords(top, bottom, side):
    """ Return a list of the texture squares for the top, bottom and side.

    """
    top = tex_coord(*top)
    bottom = tex_coord(*bottom)
    side = tex_coord(*side)
    result = []
    result.extend(top)
    result.extend(bottom)
    result.extend(side * 4)
    return result


TEXTURE_PATH = 'assets/texturas/texture.png'

GRASS = tex_coords((1, 0), (0, 1), (0, 0))
SAND = tex_coords((1, 1), (1, 1), (1, 1))
BRICK = tex_coords((2, 0), (2, 0), (2, 0))
STONE = tex_coords((2, 1), (2, 1), (2, 1))

# Blocos Criados pelo joao melónnonononoonnoon

MADEIRA = tex_coords((2, 2), (2, 2), (1, 2))
TERRA = tex_coords((0, 1), (0, 1), (0, 1))
MADEIRA_COPA = tex_coords((3, 2), (3, 2), (3, 2))
CARVAO = tex_coords((3, 0), (3, 0), (3, 0))
DIAMANTE = tex_coords((3, 1), (3, 1), (3, 1))
GRAVEL = tex_coords((0, 3), (0, 3), (0, 3))
TNT = tex_coords((3, 3), (2, 3), (1, 3))
BEDROCK = tex_coords((4, 3), (4, 3), (4, 3))
SPRUCE = tex_coords((2, 2), (2, 2), (5, 1))
BIRCH = tex_coords((6, 2), (6, 2), (5, 2))
FERRO = tex_coords ((7, 0), (7, 0), (7, 0))
OURO = tex_coords ((7, 1), (7, 1), (7, 1))
EMERALD = tex_coords ((7, 2), (7, 2), (7, 2))
WHITE_WOOL = tex_coords ((6, 1), (6, 1), (6, 1))
DIAMOND_BLOCK = tex_coords((6, 0), (6, 0), (6, 0))
GOLD_BLOCK = tex_coords((5, 0), (5, 0), (5, 0))

CRAFTING_TABLE = tex_coords((4, 0), (4, 2), (4, 1))
# Textura para TNT ativada (piscando) - usando textura mais brilhante
TNT_ACTIVATED = tex_coords((6, 3), (6, 3), (6, 3))  # Usando GRAVEL como base para efeito visual nada

FACES = [
    ( 0, 1, 0),
    ( 0,-1, 0),
    (-1, 0, 0),
    ( 1, 0, 0),
    ( 0, 0, 1),
    ( 0, 0,-1),
]


def normalize(position):
    """ Accepts `position` of arbitrary precision and returns the block
    containing that position.

    Parameters
    ----------
    position : tuple of len 3

    Returns
    -------
    block_position : tuple of ints of len 3

    """
    x, y, z = position
    x, y, z = (int(round(x)), int(round(y)), int(round(z)))
    return (x, y, z)


def sectorize(position):
    """ Returns a tuple representing the sector for the given `position`.

    Parameters
    ----------
    position : tuple of len 3

    Returns
    -------
    sector : tuple of len 3

    """
    x, y, z = normalize(position)
    x, y, z = x // SECTOR_SIZE, y // SECTOR_SIZE, z // SECTOR_SIZE
    return (x, 0, z)


class Model(object):

    def __init__(self):

        # A Batch is a collection of vertex lists for batched rendering.
        self.batch = pyglet.graphics.Batch()

        # A TextureGroup manages an OpenGL texture.
        self.group = TextureGroup(image.load(TEXTURE_PATH).get_texture())

        # A mapping from position to the texture of the block at that position.
        # This defines all the blocks that are currently in the world.
        self.world = {}

        # Same mapping as `world` but only contains blocks that are shown.
        self.shown = {}

        # Mapping from position to a pyglet `VertextList` for all shown blocks.
        self._shown = {}

        # Mapping from sector to a list of positions inside that sector.
        self.sectors = {}

        # Simple function queue implementation. The queue is populated with
        # _show_block() and _hide_block() calls
        self.queue = deque()

        self._initialize()

    def _generate_tree(self, x, y, z):
        """ Gera uma árvore na posição especificada.
        
        Parameters
        ----------
        x, y, z : int
            Posição base da árvore (onde o tronco começa).
        """
        # Altura do tronco (4 a 6 blocos)
        trunk_height = random.randint(4, 6)
        
        # Criar tronco
        for dy in xrange(trunk_height):
            trunk_y = y + dy
            trunk_pos = (x, trunk_y, z)
            # Substituir qualquer bloco que não seja GRASS ou STONE na base
            if trunk_pos not in self.world or (dy == 0 and self.world.get(trunk_pos) in [GRASS, STONE]):
                self.add_block(trunk_pos, MADEIRA, immediate=False)
        
        # Criar copa da árvore (folhas)
        top_y = y + trunk_height
        # Raio da copa (2 a 3 blocos)
        crown_radius = random.randint(2, 3)
        
        # Gerar folhas em formato esférico/oval ao redor do topo
        for dx in xrange(-crown_radius, crown_radius + 1):
            for dz in xrange(-crown_radius, crown_radius + 1):
                for dy in xrange(0, crown_radius + 1):
                    # Verificar se está dentro do raio da copa
                    distance = math.sqrt(dx**2 + dz**2 + (dy * 1.5)**2)
                    if distance <= crown_radius:
                        crown_x = x + dx
                        crown_y = top_y + dy
                        crown_z = z + dz
                        crown_pos = (crown_x, crown_y, crown_z)
                        # Não substituir o tronco
                        if not (dx == 0 and dz == 0 and dy == 0):
                            # Verificar se a posição está livre ou pode ser substituída
                            if crown_pos not in self.world or self.world.get(crown_pos) == GRASS:
                                self.add_block(crown_pos, MADEIRA_COPA, immediate=False)
    
    def _generate_spruce_tree(self, x, y, z):
        """ Gera uma árvore de spruce (pinheiro) na posição especificada.
        
        Parameters
        ----------
        x, y, z : int
            Posição base da árvore (onde o tronco começa).
        """
        # Altura do tronco (5 a 8 blocos - árvores de spruce são mais altas)
        trunk_height = random.randint(5, 8)
        
        # Criar tronco de SPRUCE
        for dy in xrange(trunk_height):
            trunk_y = y + dy
            trunk_pos = (x, trunk_y, z)
            # Substituir qualquer bloco que não seja GRASS ou STONE na base
            if trunk_pos not in self.world or (dy == 0 and self.world.get(trunk_pos) in [GRASS, STONE]):
                self.add_block(trunk_pos, SPRUCE, immediate=False)
        
        # Criar copa da árvore (folhas) - formato mais cônico para spruce
        top_y = y + trunk_height
        # Raio da copa (2 a 3 blocos)
        crown_radius = random.randint(2, 3)
        
        # Gerar folhas em formato mais cônico ao redor do topo
        for dx in xrange(-crown_radius, crown_radius + 1):
            for dz in xrange(-crown_radius, crown_radius + 1):
                for dy in xrange(0, crown_radius + 1):
                    # Verificar se está dentro do raio da copa (formato mais cônico)
                    distance = math.sqrt(dx**2 + dz**2 + (dy * 2.0)**2)
                    if distance <= crown_radius:
                        crown_x = x + dx
                        crown_y = top_y + dy
                        crown_z = z + dz
                        crown_pos = (crown_x, crown_y, crown_z)
                        # Não substituir o tronco
                        if not (dx == 0 and dz == 0 and dy == 0):
                            # Verificar se a posição está livre ou pode ser substituída
                            if crown_pos not in self.world or self.world.get(crown_pos) == GRASS:
                                self.add_block(crown_pos, MADEIRA_COPA, immediate=False)
    
    def _generate_birch_tree(self, x, y, z):
        """ Gera uma árvore de birch (bétula) na posição especificada.
        
        Parameters
        ----------
        x, y, z : int
            Posição base da árvore (onde o tronco começa).
        """
        # Altura do tronco (4 a 7 blocos - árvores de birch são médias)
        trunk_height = random.randint(4, 7)
        
        # Criar tronco de BIRCH
        for dy in xrange(trunk_height):
            trunk_y = y + dy
            trunk_pos = (x, trunk_y, z)
            # Substituir qualquer bloco que não seja GRASS ou STONE na base
            if trunk_pos not in self.world or (dy == 0 and self.world.get(trunk_pos) in [GRASS, STONE]):
                self.add_block(trunk_pos, BIRCH, immediate=False)
        
        # Criar copa da árvore (folhas) - formato similar ao normal
        top_y = y + trunk_height
        # Raio da copa (2 a 3 blocos)
        crown_radius = random.randint(2, 3)
        
        # Gerar folhas em formato esférico/oval ao redor do topo
        for dx in xrange(-crown_radius, crown_radius + 1):
            for dz in xrange(-crown_radius, crown_radius + 1):
                for dy in xrange(0, crown_radius + 1):
                    # Verificar se está dentro do raio da copa
                    distance = math.sqrt(dx**2 + dz**2 + (dy * 1.5)**2)
                    if distance <= crown_radius:
                        crown_x = x + dx
                        crown_y = top_y + dy
                        crown_z = z + dz
                        crown_pos = (crown_x, crown_y, crown_z)
                        # Não substituir o tronco
                        if not (dx == 0 and dz == 0 and dy == 0):
                            # Verificar se a posição está livre ou pode ser substituída
                            if crown_pos not in self.world or self.world.get(crown_pos) == GRASS:
                                self.add_block(crown_pos, MADEIRA_COPA, immediate=False)

    def _generate_lake(self, center_x, center_z, base_y, radius, depth):
        """ Gera um lago de água na posição especificada.
        
        Parameters
        ----------
        center_x, center_z : int
            Coordenadas x e z do centro do lago.
        base_y : int
            Altura base do lago (onde a água começa, normalmente y - 2 onde está a grama).
        radius : int
            Raio do lago em blocos.
        depth : int
            Profundidade do lago (quantas camadas de água).
        """
        # Remover grama/pedra na área do lago e criar buraco
        for dx in xrange(-radius, radius + 1):
            for dz in xrange(-radius, radius + 1):
                # Verificar se está dentro do raio (formato circular)
                distance = math.sqrt(dx**2 + dz**2)
                if distance <= radius:
                    x = center_x + dx
                    z = center_z + dz
                    
                    # Calcular profundidade local (mais profundo no centro, mais raso nas bordas)
                    local_depth = int(depth * (1.0 - (distance / float(radius)) * 0.5))
                    local_depth = max(1, local_depth)  # Mínimo de 1 bloco de profundidade
                    
                    # Remover grama e pedra abaixo para criar espaço para a água
                    # Remover de base_y (grama) até base_y - (local_depth - 1) (pedra abaixo)
                    for dy in xrange(local_depth):
                        pos = (x, base_y - dy, z)
                        if pos in self.world:
                            self.remove_block(pos, immediate=False)
                    
                    # Adicionar fundo sólido de pedra no fundo do lago
                    # Isso evita que o jogador caia através do mundo
                    bottom_y = base_y - local_depth
                    bottom_pos = (x, bottom_y, z)
                    # Verificar se não há bloco no fundo e adicionar pedra
                    if bottom_pos not in self.world:
                        self.add_block(bottom_pos, STONE, immediate=False)
                    
                    # Adicionar água começando na altura da grama (base_y)
                    # A superfície da água fica exatamente no mesmo nível onde estava a grama
                    # As camadas abaixo (base_y - 1, base_y - 2, etc.) criam profundidade
                    # NOTA: WATER foi removido, então este código está desabilitado
                    # for water_layer in xrange(local_depth):
                    #     water_y = base_y - water_layer
                    #     water_pos = (x, water_y, z)
                    #     # Adicionar água: primeira camada em base_y (altura da grama), outras abaixo
                    #     self.add_block(water_pos, WATER, immediate=False)

    def _initialize(self):
        """ Initialize the world by placing all the blocks.

        """
        n = 64  # 1/2 width and height of world (128x128 blocos)
        s = 1  # step size
        y = 0  # initial y height
        
        # Otimização: gerar blocos raros durante a criação inicial para evitar loop duplo
        for x in xrange(-n, n + 1, s):
            for z in xrange(-n, n + 1, s):
                # create a layer stone an grass everywhere.
                self.add_block((x, y - 2, z), GRASS, immediate=False)
                # TERRA na camada abaixo da grama (substituindo a primeira camada de pedra)
                self.add_block((x, y - 3, z), TERRA, immediate=False)
                # Criar mais camadas de STONE em profundidade (reduzido para otimização)
                for depth in xrange(-4, -7, -1):  # De y -4 até y -6 (3 camadas)
                    position = (x, depth, z)
                    rand = random.random()
                    # 0.25% de chance de ser DIAMOND_BLOCK (mais raro)
                    if rand < 0.0025:
                        self.add_block(position, DIAMOND_BLOCK, immediate=False)
                    # 1% de chance de ser EMERALD
                    elif rand < 0.0125:
                        self.add_block(position, EMERALD, immediate=False)
                    # 2% de chance de ser GOLD_BLOCK
                    elif rand < 0.0325:
                        self.add_block(position, GOLD_BLOCK, immediate=False)
                    # 5% de chance de ser DIAMANTE
                    elif rand < 0.0825:
                        self.add_block(position, DIAMANTE, immediate=False)
                    # 10% de chance de ser OURO
                    elif rand < 0.1825:
                        self.add_block(position, OURO, immediate=False)
                    # 11% de chance de ser FERRO
                    elif rand < 0.2925:
                        self.add_block(position, FERRO, immediate=False)
                    # 12.5% de chance de ser CARVÃO
                    elif rand < 0.4175:
                        self.add_block(position, CARVAO, immediate=False)
                    else:
                        self.add_block(position, STONE, immediate=False)
                # Camada de BEDROCK (1 bloco abaixo do mundo, não pode ser quebrada)
                self.add_block((x, y - 7, z), BEDROCK, immediate=False)
                if x in (-n, n) or z in (-n, n):
                    # create outer walls.
                    for dy in xrange(-2, 3):
                        self.add_block((x, y + dy, z), BEDROCK, immediate=False)

        # generate the hills randomly
        o = n - 10
        for _ in xrange(120):
            a = random.randint(-o, o)  # x position of the hill
            b = random.randint(-o, o)  # z position of the hill
            c = -1  # base of the hill
            h = random.randint(1, 6)  # height of the hill
            s = random.randint(4, 8)  # 2 * s is the side length of the hill
            d = 1  # how quickly to taper off the hills
            t = random.choice([GRASS, SAND, BRICK])
            for y in xrange(c, c + h):
                for x in xrange(a - s, a + s + 1):
                    for z in xrange(b - s, b + s + 1):
                        if (x - a) ** 2 + (z - b) ** 2 > (s + 1) ** 2:
                            continue
                        if (x - 0) ** 2 + (z - 0) ** 2 < 5 ** 2:
                            continue
                        self.add_block((x, y, z), t, immediate=False)
                s -= d  # decrement side length so hills taper off

        # # Gerar lagos aleatoriamente no mapa
        # num_lakes = min(n // 20, 15)  # Número de lagos proporcional ao tamanho do mapa
        # for _ in xrange(num_lakes):
        #     lake_x = random.randint(-o, o)  # x position do lago
        #     lake_z = random.randint(-o, o)  # z position do lago
        #     # Verificar se não está muito perto do spawn (evitar lagos no centro)
        #     if (lake_x - 0) ** 2 + (lake_z - 0) ** 2 < 10 ** 2:
        #         continue
        #     # Raio do lago (4 a 8 blocos)
        #     lake_radius = random.randint(4, 8)
        #     # Profundidade do lago (2 a 4 blocos de água)
        #     lake_depth = random.randint(2, 4)
        #     # Base do lago (y - 2 é onde está a grama)
        #     lake_base_y = y - 2
        #     # Gerar o lago
        #     self._generate_lake(lake_x, lake_z, lake_base_y, lake_radius, lake_depth)

        # Gerar TNT aleatoriamente no mapa (4% de chance)
        # Usar step = 1 (s foi modificado no loop de colinas)
        for x in xrange(-n + 5, n - 4, 1):
            for z in xrange(-n + 5, n - 4, 1):
                # 4% de chance de gerar TNT nesta posição
                if random.random() < 0.04:
                    # Colocar TNT na superfície (y - 1), acima da grama
                    tnt_pos = (x, y - 1, z)
                    # Verificar se há GRASS abaixo e se a posição está livre
                    grass_pos = (x, y - 2, z)
                    if grass_pos in self.world and self.world[grass_pos] == GRASS:
                        # Se a posição da TNT estiver livre, colocar
                        if tnt_pos not in self.world:
                            self.add_block(tnt_pos, TNT, immediate=False)

        # Gerar árvores aleatoriamente na superfície
        # Gerar árvores em posições aleatórias onde há GRASS
        num_trees = min(n // 2, 500)  # Aumentado para ter mais árvores visíveis
        trees_placed = 0
        attempts = 0
        max_attempts = num_trees * 10  # Limitar tentativas para evitar loop infinito
        
        while trees_placed < num_trees and attempts < max_attempts:
            attempts += 1
            tree_x = random.randint(-n + 10, n - 10)
            tree_z = random.randint(-n + 10, n - 10)
            # Verificar se há GRASS nesta posição (y - 2 é a camada de GRASS)
            grass_pos = (tree_x, y - 2, tree_z)
            if grass_pos in self.world and self.world[grass_pos] == GRASS:
                # Verificar se a posição acima está livre (onde o tronco vai começar)
                trunk_pos = (tree_x, y - 1, tree_z)
                if trunk_pos not in self.world:
                    # Escolher aleatoriamente entre os tipos de árvore
                    tree_type = random.random()
                    if tree_type < 0.33:
                        # Gerar árvore normal (MADEIRA)
                        self._generate_tree(tree_x, y - 1, tree_z)
                    elif tree_type < 0.66:
                        # Gerar árvore de spruce (SPRUCE)
                        self._generate_spruce_tree(tree_x, y - 1, tree_z)
                    else:
                        # Gerar árvore de birch (BIRCH)
                        self._generate_birch_tree(tree_x, y - 1, tree_z)
                    trees_placed += 1
        
        # Gerar cubos de WHITE_WOOL (2x2) aleatoriamente na superfície
        # Gerar cubos em posições aleatórias onde há GRASS
        num_wool_attempts = n * n  # Tentar em várias posições
        wool_placed = 0
        
        for _ in xrange(num_wool_attempts):
            # 2% de chance de tentar gerar um cubo
            if random.random() < 0.02:
                wool_x = random.randint(-n + 5, n - 5)
                wool_z = random.randint(-n + 5, n - 5)
                
                # Verificar se há GRASS na área 2x2
                can_place = True
                for dx in xrange(2):
                    for dz in xrange(2):
                        check_x = wool_x + dx
                        check_z = wool_z + dz
                        grass_pos = (check_x, y - 2, check_z)
                        block_pos = (check_x, y - 1, check_z)
                        
                        # Verificar se há GRASS abaixo e se a posição está livre
                        if grass_pos not in self.world or self.world[grass_pos] != GRASS:
                            can_place = False
                            break
                        if block_pos in self.world:
                            can_place = False
                            break
                    if not can_place:
                        break
                
                # Se pode colocar, gerar o cubo 2x2
                if can_place:
                    for dx in xrange(2):
                        for dz in xrange(2):
                            block_pos = (wool_x + dx, y - 1, wool_z + dz)
                            self.add_block(block_pos, WHITE_WOOL, immediate=False)
                    wool_placed += 1

    def hit_test(self, position, vector, max_distance=8):
        """ Line of sight search from current position. If a block is
        intersected it is returned, along with the block previously in the line
        of sight. If no block is found, return None, None.

        Parameters
        ----------
        position : tuple of len 3
            The (x, y, z) position to check visibility from.
        vector : tuple of len 3
            The line of sight vector.
        max_distance : int
            How many blocks away to search for a hit.

        """
        m = 8
        x, y, z = position
        dx, dy, dz = vector
        previous = None
        for _ in xrange(max_distance * m):
            key = normalize((x, y, z))
            if key != previous and key in self.world:
                return key, previous
            previous = key
            x, y, z = x + dx / m, y + dy / m, z + dz / m
        return None, None

    def exposed(self, position):
        """ Returns False is given `position` is surrounded on all 6 sides by
        blocks, True otherwise.

        """
        x, y, z = position
        for dx, dy, dz in FACES:
            if (x + dx, y + dy, z + dz) not in self.world:
                return True
        return False

    def add_block(self, position, texture, immediate=True):
        """ Add a block with the given `texture` and `position` to the world.

        Parameters
        ----------
        position : tuple of len 3
            The (x, y, z) position of the block to add.
        texture : list of len 3
            The coordinates of the texture squares. Use `tex_coords()` to
            generate.
        immediate : bool
            Whether or not to draw the block immediately.

        """
        if position in self.world:
            self.remove_block(position, immediate)
        self.world[position] = texture
        self.sectors.setdefault(sectorize(position), []).append(position)
        if immediate:
            if self.exposed(position):
                self.show_block(position)
            self.check_neighbors(position)

    def remove_block(self, position, immediate=True):
        """ Remove the block at the given `position`.

        Parameters
        ----------
        position : tuple of len 3
            The (x, y, z) position of the block to remove.
        immediate : bool
            Whether or not to immediately remove block from canvas.

        """
        # Verificar se é BEDROCK - não pode ser quebrada
        if position in self.world and self.world[position] == BEDROCK:
            return  # Não permite remover BEDROCK
        
        del self.world[position]
        self.sectors[sectorize(position)].remove(position)
        if immediate:
            if position in self.shown:
                self.hide_block(position)
            self.check_neighbors(position)

    def check_neighbors(self, position):
        """ Check all blocks surrounding `position` and ensure their visual
        state is current. This means hiding blocks that are not exposed and
        ensuring that all exposed blocks are shown. Usually used after a block
        is added or removed.

        """
        x, y, z = position
        for dx, dy, dz in FACES:
            key = (x + dx, y + dy, z + dz)
            if key not in self.world:
                continue
            if self.exposed(key):
                if key not in self.shown:
                    self.show_block(key)
            else:
                if key in self.shown:
                    self.hide_block(key)

    def show_block(self, position, immediate=True):
        """ Show the block at the given `position`. This method assumes the
        block has already been added with add_block()

        Parameters
        ----------
        position : tuple of len 3
            The (x, y, z) position of the block to show.
        immediate : bool
            Whether or not to show the block immediately.

        """
        texture = self.world[position]
        self.shown[position] = texture
        if immediate:
            self._show_block(position, texture)
        else:
            self._enqueue(self._show_block, position, texture)

    def _show_block(self, position, texture):
        """ Private implementation of the `show_block()` method.

        Parameters
        ----------
        position : tuple of len 3
            The (x, y, z) position of the block to show.
        texture : list of len 3
            The coordinates of the texture squares. Use `tex_coords()` to
            generate.

        """
        x, y, z = position
        vertex_data = cube_vertices(x, y, z, 0.5)
        texture_data = list(texture)
        # create vertex list
        self._shown[position] = self.batch.add(24, GL_QUADS, self.group,
            ('v3f/static', vertex_data),
            ('t2f/static', texture_data))

    def hide_block(self, position, immediate=True):
        """ Hide the block at the given `position`. Hiding does not remove the
        block from the world.

        Parameters
        ----------
        position : tuple of len 3
            The (x, y, z) position of the block to hide.
        immediate : bool
            Whether or not to immediately remove the block from the canvas.

        """
        self.shown.pop(position)
        if immediate:
            self._hide_block(position)
        else:
            self._enqueue(self._hide_block, position)

    def _hide_block(self, position):
        """ Private implementation of the 'hide_block()` method.

        """
        self._shown.pop(position).delete()

    def show_sector(self, sector):
        """ Ensure all blocks in the given sector that should be shown are
        drawn to the canvas.

        """
        for position in self.sectors.get(sector, []):
            if position not in self.shown and self.exposed(position):
                self.show_block(position, False)

    def hide_sector(self, sector):
        """ Ensure all blocks in the given sector that should be hidden are
        removed from the canvas.

        """
        for position in self.sectors.get(sector, []):
            if position in self.shown:
                self.hide_block(position, False)

    def change_sectors(self, before, after):
        """ Move from sector `before` to sector `after`. A sector is a
        contiguous x, y sub-region of world. Sectors are used to speed up
        world rendering.

        """
        before_set = set()
        after_set = set()
        pad = 4
        for dx in xrange(-pad, pad + 1):
            for dy in [0]:  # xrange(-pad, pad + 1):
                for dz in xrange(-pad, pad + 1):
                    if dx ** 2 + dy ** 2 + dz ** 2 > (pad + 1) ** 2:
                        continue
                    if before:
                        x, y, z = before
                        before_set.add((x + dx, y + dy, z + dz))
                    if after:
                        x, y, z = after
                        after_set.add((x + dx, y + dy, z + dz))
        show = after_set - before_set
        hide = before_set - after_set
        for sector in show:
            self.show_sector(sector)
        for sector in hide:
            self.hide_sector(sector)

    def _enqueue(self, func, *args):
        """ Add `func` to the internal queue.

        """
        self.queue.append((func, args))

    def _dequeue(self):
        """ Pop the top function from the internal queue and call it.

        """
        func, args = self.queue.popleft()
        func(*args)

    def process_queue(self):
        """ Process the entire queue while taking periodic breaks. This allows
        the game loop to run smoothly. The queue contains calls to
        _show_block() and _hide_block() so this method should be called if
        add_block() or remove_block() was called with immediate=False

        """
        start = time.perf_counter()
        while self.queue and time.perf_counter() - start < 1.0 / TICKS_PER_SEC:
            self._dequeue()

    def process_entire_queue(self):
        """ Process the entire queue with no breaks.

        """
        while self.queue:
            self._dequeue()


class Window(pyglet.window.Window):

    def __init__(self, *args, **kwargs):
        # Extrair game_mode dos kwargs antes de passar para super
        self.game_mode = kwargs.pop('game_mode', 'creative')  # Padrão: creative
        super(Window, self).__init__(*args, **kwargs)

        # Inicializar label como None primeiro
        self.label = None
        
        # Criar label logo após, garantindo que height esteja disponível
        try:
            self.label = pyglet.text.Label('', font_name='Arial', font_size=18,
                x=10, y=self.height - 10, anchor_x='left', anchor_y='top',
                color=(0, 0, 0, 255))
        except:
            # Se falhar, criar com valores padrão
            self.label = pyglet.text.Label('', font_name='Arial', font_size=18,
                x=10, y=590, anchor_x='left', anchor_y='top',
                color=(0, 0, 0, 255))

        # Whether or not the window exclusively captures the mouse.
        self.exclusive = False

        # When flying gravity has no effect and speed is increased.
        self.flying = False

        # Strafing is moving lateral to the direction you are facing,
        # e.g. moving to the left or right while continuing to face forward.
        #
        # First element is -1 when moving forward, 1 when moving back, and 0
        # otherwise. The second element is -1 when moving left, 1 when moving
        # right, and 0 otherwise.
        self.strafe = [0, 0]

        # Current (x, y, z) position in the world, specified with floats. Note
        # that, perhaps unlike in math class, the y-axis is the vertical axis.
        self.position = (0, 0, 0)

        # First element is rotation of the player in the x-z plane (ground
        # plane) measured from the z-axis down. The second is the rotation
        # angle from the ground plane up. Rotation is in degrees.
        #
        # The vertical plane rotation ranges from -90 (looking straight down) to
        # 90 (looking straight up). The horizontal rotation range is unbounded.
        self.rotation = (0, 0)

        # Which sector the player is currently in.
        self.sector = None

        # The crosshairs at the center of the screen (stored as coordinates).
        self.reticle = None

        # Velocity in the y (upward) direction.
        self.dy = 0

        # Mapeamento de teclas numéricas para blocos
        # Tecla 1 = GRASS, 2 = STONE, 3 = TNT, 4 = MADEIRA, 5 = MADEIRA_COPA,
        # 6 = BRICK, 7 = GRAVEL, 8 = CARVAO, 9 = DIAMANTE, 0 = SAND
        self.block_map = {
            key._1: GRASS,
            key._2: STONE,
            key._3: TNT,
            key._4: MADEIRA,
            key._5: MADEIRA_COPA,
            key._6: BRICK,
            key._7: GRAVEL,
            key._8: CARVAO,
            key._9: DIAMANTE,
            key._0: SAND
        }

        # O bloco atual que o usuário pode colocar
        self.block = GRASS  # Padrão: GRASS (tecla 1)

        # Convenience list of num keys.
        self.num_keys = [
            key._1, key._2, key._3, key._4, key._5,
            key._6, key._7, key._8, key._9, key._0]

        # Instance of the model that handles the world.
        self.model = Model()

        # Rastrear TNTs que estão piscando/explodindo
        # Formato: {position: {'start_time': float, 'blink_state': bool}}
        self.active_tnt = {}
        
        # Sistema de Crafting
        self.crafting_open = False  # Se o menu de crafting está aberto
        # Converter texturas em tuplas para usar como chaves de dicionário
        def texture_to_tuple(tex):
            """ Converte uma textura (lista de floats) em tupla para usar como chave de dicionário.
            """
            # tex_coords retorna uma lista plana de floats, então apenas convertemos para tupla
            return tuple(tex)
        
        self.crafting_recipes = {
            # Receitas: {resultado (tupla): {'ingredients': [(texture, quantidade), ...], 'result_count': int, 'texture': lista original}}
            texture_to_tuple(MADEIRA): {
                'ingredients': [(MADEIRA_COPA, 1)],
                'result_count': 4,
                'texture': MADEIRA
            },
            texture_to_tuple(BRICK): {
                'ingredients': [(STONE, 4)],
                'result_count': 4,
                'texture': BRICK
            },
            # Adicionar mais receitas conforme necessário
        }
        
        # Sistema de Survival
        if self.game_mode == 'survival':
            self.health = 20  # Vida máxima: 20 (como Minecraft)
            self.max_health = 20
            # Inventário/hotbar (9 slots)
            self.inventory = {
                0: {'texture': CRAFTING_TABLE, 'count': 1},  # Crafting table no primeiro slot
                1: None, 2: None, 3: None, 4: None,
                5: None, 6: None, 7: None, 8: None
            }
            self.hotbar_selected = 0  # Slot selecionado na hotbar
            # Drops coletados (itens no chão)
            self.drops = []  # Lista de drops: [(position, texture, pickup_time)]
            # Mobs
            self.mobs = []  # Lista de mobs: [{'type': 'pig'|'cow', 'position': (x,y,z), 'velocity': (dx,dy,dz)}]
            # Tempo do dia (0.0 = meio-dia, 0.5 = meia-noite)
            self.day_time = 0.0  # Ciclo de 0 a 1 (24 horas do jogo = 20 minutos reais)
            self.day_speed = 1.0 / (20 * 60 * TICKS_PER_SEC)  # 20 minutos = 1 ciclo
        else:
            # Modo Creative: sem vida, blocos infinitos
            self.health = None
            self.max_health = None
            self.inventory = None
            self.hotbar_selected = 0
            self.drops = []
            self.mobs = []
            self.day_time = 0.0
            self.day_speed = 1.0 / (20 * 60 * TICKS_PER_SEC)
        
        # Sistema de Chat
        self.chat_open = False
        self.chat_message = ""  # Mensagem atual sendo digitada
        self.chat_history = []  # Histórico de mensagens (máximo de 10 mensagens)
        self.player_name = "Steve"
        self.max_chat_history = 10  # Número máximo de mensagens no histórico

        # Label já foi criado no início do __init__

        # Criar reticle inicial
        x, y = self.width // 2, self.height // 2
        n = 10
        self.reticle = pyglet.graphics.vertex_list(4,
            ('v2i', (x - n, y, x + n, y, x, y - n, x, y + n))
        )

        # Gerar mobs iniciais no modo Survival
        if self.game_mode == 'survival':
            self.generate_initial_mobs()

        # This call schedules the `update()` method to be called
        # TICKS_PER_SEC. This is the main game event loop.
        pyglet.clock.schedule_interval(self.update, 1.0 / TICKS_PER_SEC)

    def set_exclusive_mouse(self, exclusive):
        """ If `exclusive` is True, the game will capture the mouse, if False
        the game will ignore the mouse.

        """
        super(Window, self).set_exclusive_mouse(exclusive)
        self.exclusive = exclusive

    def explode_tnt(self, dt, position):
        """ Explode TNT removendo blocos em um raio.
        
        Parameters
        ----------
        dt : float
            Delta time (necessário para pyglet.clock.schedule_once).
        position : tuple of len 3
            Posição (x, y, z) da TNT que está explodindo.
        """
        # Verificar se a TNT ainda existe e está ativa
        if position not in self.active_tnt:
            return
        
        x, y, z = position
        radius = 3  # Raio da explosão em blocos
        
        # Remover da lista de TNTs ativas primeiro para evitar chamadas duplicadas
        del self.active_tnt[position]
        
        # Coletar todos os blocos a serem removidos primeiro
        blocks_to_remove = []
        
        # Remover blocos em um raio esférico
        for dx in xrange(-radius, radius + 1):
            for dy in xrange(-radius, radius + 1):
                for dz in xrange(-radius, radius + 1):
                    # Calcular distância do centro da explosão
                    distance = math.sqrt(dx**2 + dy**2 + dz**2)
                    if distance <= radius:
                        block_pos = (x + dx, y + dy, z + dz)
                        # Adicionar à lista se existir e não for BEDROCK
                        if block_pos in self.model.world:
                            # BEDROCK não pode ser destruída por explosões
                            if self.model.world[block_pos] != BEDROCK:
                                blocks_to_remove.append(block_pos)
        
        # Remover todos os blocos coletados
        for block_pos in blocks_to_remove:
            try:
                self.model.remove_block(block_pos)
            except:
                # Ignorar erros ao remover blocos (pode já ter sido removido)
                pass

    def _create_explosion_callback(self, position):
        """ Cria um callback para explosão da TNT.
        
        Parameters
        ----------
        position : tuple of len 3
            Posição da TNT a explodir.
            
        Returns
        -------
        callback : function
            Função callback para schedule_once.
        """
        def explosion_callback(dt):
            self.explode_tnt(dt, position)
        return explosion_callback

    def activate_tnt(self, position):
        """ Ativa uma TNT fazendo ela piscar e explodir após 3 segundos.
        
        Parameters
        ----------
        position : tuple of len 3
            Posição (x, y, z) da TNT a ser ativada.
        """
        if position not in self.active_tnt:
            self.active_tnt[position] = {
                'start_time': time.time(),
                'blink_state': False
            }
            # Agendar explosão após 3 segundos
            callback = self._create_explosion_callback(position)
            pyglet.clock.schedule_once(callback, 3.0)

    def update_tnt_blinking(self):
        """ Atualiza o estado de piscar das TNTs ativas.
        """
        current_time = time.time()
        tnt_to_remove = []
        
        for position, tnt_data in self.active_tnt.items():
            elapsed = current_time - tnt_data['start_time']
            
            # Se passaram 3 segundos, a explosão já foi agendada, apenas remover
            if elapsed >= 3.0:
                tnt_to_remove.append(position)
                continue
            
            # Fazer piscar a cada 0.2 segundos (5 vezes por segundo)
            # Usar int(elapsed * 5) para alternar a cada 0.2s
            new_blink_state = (int(elapsed * 5) % 2 == 0)
            
            # Se o estado mudou, atualizar a textura
            if new_blink_state != tnt_data['blink_state']:
                tnt_data['blink_state'] = new_blink_state
                # Verificar se o bloco ainda existe antes de atualizar
                if position in self.model.world:
                    try:
                        # Alternar entre TNT normal e TNT_ACTIVATED para criar efeito de piscar
                        if new_blink_state:
                            # Estado "ligado" - usar textura ativada
                            self.model.add_block(position, TNT_ACTIVATED, immediate=True)
                        else:
                            # Estado "desligado" - usar textura normal
                            self.model.add_block(position, TNT, immediate=True)
                    except (KeyError, AttributeError):
                        # Se houver erro ao atualizar (bloco foi removido), remover da lista
                        tnt_to_remove.append(position)
        
        # Remover TNTs que já explodiram
        for pos in tnt_to_remove:
            if pos in self.active_tnt:
                del self.active_tnt[pos]

    def create_drop(self, position, texture):
        """ Cria um drop quando um bloco é quebrado no modo Survival.
        
        Parameters
        ----------
        position : tuple of len 3
            Posição onde o bloco foi quebrado.
        texture : list
            Textura do bloco quebrado (será o item do drop).
        """
        if self.game_mode != 'survival':
            return
        
        # Criar drop na posição do bloco quebrado
        drop = {
            'position': position,
            'texture': texture,
            'pickup_time': time.time() + 0.5,  # Pode ser coletado após 0.5 segundos
            'velocity': (random.uniform(-0.1, 0.1), 0.1, random.uniform(-0.1, 0.1))  # Pequeno impulso
        }
        self.drops.append(drop)
    
    def collect_drops(self):
        """ Coleta drops próximos ao jogador no modo Survival.
        """
        if self.game_mode != 'survival':
            return
        
        player_x, player_y, player_z = self.position
        pickup_radius = 2.0  # Raio de coleta
        
        drops_to_remove = []
        for i, drop in enumerate(self.drops):
            drop_x, drop_y, drop_z = drop['position']
            distance = math.sqrt((player_x - drop_x)**2 + (player_y - drop_y)**2 + (player_z - drop_z)**2)
            
            # Verificar se pode ser coletado (tempo passou e está próximo)
            if time.time() >= drop['pickup_time'] and distance <= pickup_radius:
                # Adicionar ao inventário
                self.add_to_inventory(drop['texture'])
                drops_to_remove.append(i)
        
        # Remover drops coletados (em ordem reversa para não quebrar índices)
        for i in reversed(drops_to_remove):
            self.drops.pop(i)
    
    def add_to_inventory(self, texture):
        """ Adiciona um item ao inventário no modo Survival.
        
        Parameters
        ----------
        texture : list
            Textura do item a ser adicionado.
        """
        if self.game_mode != 'survival':
            return
        
        # Procurar slot vazio ou com o mesmo item
        for slot in xrange(9):
            if self.inventory[slot] is None:
                self.inventory[slot] = {'texture': texture, 'count': 1}
                return
            elif self.inventory[slot]['texture'] == texture:
                self.inventory[slot]['count'] += 1
                return
        
        # Se inventário cheio, descartar item
    
    def use_inventory_item(self, slot):
        """ Usa um item do inventário (coloca bloco) no modo Survival.
        
        Parameters
        ----------
        slot : int
            Slot do inventário a ser usado (0-8).
        """
        if self.game_mode != 'survival':
            return True  # Creative: sempre pode colocar
        
        if slot not in self.inventory or self.inventory[slot] is None:
            return False  # Slot vazio
        
        # Usar um item do slot
        self.inventory[slot]['count'] -= 1
        if self.inventory[slot]['count'] <= 0:
            self.inventory[slot] = None
        
        return True
    
    def generate_initial_mobs(self):
        """ Gera mobs iniciais no mundo no modo Survival.
        """
        if self.game_mode != 'survival':
            return
        
        num_mobs = 20  # Número de mobs a gerar
        spawn_radius = 50  # Raio de spawn ao redor do jogador
        
        for _ in xrange(num_mobs):
            # Posição aleatória ao redor do spawn
            angle = random.uniform(0, 2 * math.pi)
            distance = random.uniform(10, spawn_radius)
            x = math.cos(angle) * distance
            z = math.sin(angle) * distance
            y = 0  # Altura inicial
            
            # Encontrar altura do chão
            for check_y in xrange(10, -10, -1):
                if (int(x), check_y - 1, int(z)) in self.model.world:
                    y = check_y
                    break
            
            # Tipo aleatório de mob
            mob_type = random.choice(['pig', 'cow'])
            
            mob = {
                'type': mob_type,
                'position': (x, y, z),
                'velocity': (random.uniform(-0.02, 0.02), 0, random.uniform(-0.02, 0.02)),
                'rotation': random.uniform(0, 360),  # Rotação aleatória
                'change_direction_time': time.time() + random.uniform(2, 5)  # Mudar direção periodicamente
            }
            self.mobs.append(mob)
    
    def update_mobs(self, dt):
        """ Atualiza posição e comportamento dos mobs.
        
        Parameters
        ----------
        dt : float
            Delta time desde a última atualização.
        """
        if self.game_mode != 'survival':
            return
        
        current_time = time.time()
        
        for mob in self.mobs:
            x, y, z = mob['position']
            dx, dy, dz = mob['velocity']
            
            # Mudar direção periodicamente
            if current_time >= mob['change_direction_time']:
                angle = random.uniform(0, 2 * math.pi)
                speed = random.uniform(0.01, 0.03)
                mob['velocity'] = (math.cos(angle) * speed, 0, math.sin(angle) * speed)
                mob['change_direction_time'] = current_time + random.uniform(2, 5)
            
            # Atualizar posição
            new_x = x + dx
            new_z = z + dz
            
            # Verificar colisão com blocos (simplificado - apenas verificar altura)
            ground_y = y
            for check_y in xrange(int(y) + 2, int(y) - 3, -1):
                if (int(new_x), check_y, int(new_z)) in self.model.world:
                    ground_y = check_y + 1
                    break
            
            # Atualizar posição do mob
            mob['position'] = (new_x, ground_y, new_z)
            
            # Manter mobs dentro de um raio do jogador
            player_x, player_y, player_z = self.position
            distance = math.sqrt((new_x - player_x)**2 + (new_z - player_z)**2)
            if distance > 100:
                # Teleportar mob de volta para perto do jogador
                angle = random.uniform(0, 2 * math.pi)
                mob['position'] = (player_x + math.cos(angle) * 20, ground_y, player_z + math.sin(angle) * 20)

    def get_sight_vector(self):
        """ Returns the current line of sight vector indicating the direction
        the player is looking.

        """
        x, y = self.rotation
        # y ranges from -90 to 90, or -pi/2 to pi/2, so m ranges from 0 to 1 and
        # is 1 when looking ahead parallel to the ground and 0 when looking
        # straight up or down.
        m = math.cos(math.radians(y))
        # dy ranges from -1 to 1 and is -1 when looking straight down and 1 when
        # looking straight up.
        dy = math.sin(math.radians(y))
        dx = math.cos(math.radians(x - 90)) * m
        dz = math.sin(math.radians(x - 90)) * m
        return (dx, dy, dz)

    def get_motion_vector(self):
        """ Returns the current motion vector indicating the velocity of the
        player.

        Returns
        -------
        vector : tuple of len 3
            Tuple containing the velocity in x, y, and z respectively.

        """
        if any(self.strafe):
            x, y = self.rotation
            strafe = math.degrees(math.atan2(*self.strafe))
            y_angle = math.radians(y)
            x_angle = math.radians(x + strafe)
            if self.flying:
                m = math.cos(y_angle)
                dy = math.sin(y_angle)
                if self.strafe[1]:
                    # Moving left or right.
                    dy = 0.0
                    m = 1
                if self.strafe[0] > 0:
                    # Moving backwards.
                    dy *= -1
                # When you are flying up or down, you have less left and right
                # motion.
                dx = math.cos(x_angle) * m
                dz = math.sin(x_angle) * m
            else:
                dy = 0.0
                dx = math.cos(x_angle)
                dz = math.sin(x_angle)
        else:
            dy = 0.0
            dx = 0.0
            dz = 0.0
        return (dx, dy, dz)

    def update(self, dt):
        """ This method is scheduled to be called repeatedly by the pyglet
        clock.

        Parameters
        ----------
        dt : float
            The change in time since the last call.

        """
        # Atualizar piscar das TNTs ativas
        self.update_tnt_blinking()
        
        # No modo Survival: coletar drops, atualizar mobs e ciclo dia/noite
        if self.game_mode == 'survival':
            self.collect_drops()
            self.update_mobs(dt)
            # Atualizar tempo do dia
            self.day_time += self.day_speed * dt
            if self.day_time >= 1.0:
                self.day_time -= 1.0
        else:
            # Modo Creative também tem ciclo dia/noite
            self.day_time += self.day_speed * dt
            if self.day_time >= 1.0:
                self.day_time -= 1.0
        
        self.model.process_queue()
        sector = sectorize(self.position)
        if sector != self.sector:
            self.model.change_sectors(self.sector, sector)
            if self.sector is None:
                self.model.process_entire_queue()
            self.sector = sector
        m = 8
        dt = min(dt, 0.2)
        for _ in xrange(m):
            self._update(dt / m)

    def _update(self, dt):
        """ Private implementation of the `update()` method. This is where most
        of the motion logic lives, along with gravity and collision detection.

        Parameters
        ----------
        dt : float
            The change in time since the last call.

        """
        # walking
        speed = FLYING_SPEED if self.flying else WALKING_SPEED
        d = dt * speed # distance covered this tick.
        dx, dy, dz = self.get_motion_vector()
        # New position in space, before accounting for gravity.
        dx, dy, dz = dx * d, dy * d, dz * d
        # gravity
        if not self.flying:
            # Update your vertical speed: if you are falling, speed up until you
            # hit terminal velocity; if you are jumping, slow down until you
            # start falling.
            self.dy -= dt * GRAVITY
            self.dy = max(self.dy, -TERMINAL_VELOCITY)
            dy += self.dy * dt
        # collisions
        x, y, z = self.position
        x, y, z = self.collide((x + dx, y + dy, z + dz), PLAYER_HEIGHT)
        self.position = (x, y, z)

    def collide(self, position, height):
        """ Checks to see if the player at the given `position` and `height`
        is colliding with any blocks in the world.

        Parameters
        ----------
        position : tuple of len 3
            The (x, y, z) position to check for collisions at.
        height : int or float
            The height of the player.

        Returns
        -------
        position : tuple of len 3
            The new position of the player taking into account collisions.

        """
        # How much overlap with a dimension of a surrounding block you need to
        # have to count as a collision. If 0, touching terrain at all counts as
        # a collision. If .49, you sink into the ground, as if walking through
        # tall grass. If >= .5, you'll fall through the ground.
        pad = 0.25
        p = list(position)
        np = normalize(position)
        for face in FACES:  # check all surrounding blocks
            for i in xrange(3):  # check each dimension independently
                if not face[i]:
                    continue
                # How much overlap you have with this dimension.
                d = (p[i] - np[i]) * face[i]
                if d < pad:
                    continue
                # Converter height para inteiro (arredondar para cima para cobrir toda altura)
                height_int = int(math.ceil(height))
                for dy in xrange(height_int):  # check each height
                    op = list(np)
                    op[1] -= dy
                    op[i] += face[i]
                    if tuple(op) not in self.model.world:
                        continue
                    # Verificar colisão com blocos
                    block_texture = self.model.world.get(tuple(op))
                    # Água não é sólida, mas como WATER foi removido, não há verificação aqui
                    p[i] -= (d - pad) * face[i]
                    if face == (0, -1, 0) or face == (0, 1, 0):
                        # You are colliding with the ground or ceiling, so stop
                        # falling / rising.
                        self.dy = 0
                    break
        return tuple(p)

    def on_mouse_press(self, x, y, button, modifiers):
        """ Called when a mouse button is pressed. See pyglet docs for button
        amd modifier mappings.

        Parameters
        ----------
        x, y : int
            The coordinates of the mouse click. Always center of the screen if
            the mouse is captured.
        button : int
            Number representing mouse button that was clicked. 1 = left button,
            4 = right button.
        modifiers : int
            Number representing any modifying keys that were pressed when the
            mouse button was clicked.

        """
        # Se o menu de crafting estiver aberto, processar cliques no menu
        if self.crafting_open:
            self.handle_crafting_click(x, y, button)
            return
        
        if self.exclusive:
            vector = self.get_sight_vector()
            block, previous = self.model.hit_test(self.position, vector)
            if (button == mouse.RIGHT) or \
                    ((button == mouse.LEFT) and (modifiers & key.MOD_CTRL)):
                # ON OSX, control + left click = right click.
                if previous:
                    # No modo Survival, verificar se tem o bloco no inventário
                    if self.game_mode == 'survival':
                        # Verificar se há bloco selecionado e se está no inventário
                        if self.block is not None and self.use_inventory_item(self.hotbar_selected):
                            self.model.add_block(previous, self.block)
                    else:
                        # Modo Creative: blocos infinitos
                        if self.block is not None:
                            self.model.add_block(previous, self.block)
            elif button == pyglet.window.mouse.LEFT and block:
                # Verificar se é TNT - se for, ativar em vez de quebrar
                texture = self.model.world.get(block)
                if texture == TNT:
                    # Ativar TNT (fazer piscar e explodir após 3 segundos)
                    self.activate_tnt(block)
                elif texture == CRAFTING_TABLE:
                    # Abrir menu de crafting
                    self.crafting_open = True
                    self.set_exclusive_mouse(False)  # Liberar mouse para usar o menu
                elif texture == BEDROCK:
                    # BEDROCK não pode ser quebrada
                    pass  # Não fazer nada
                else:
                    # No modo Survival, gerar drop ao quebrar bloco
                    if self.game_mode == 'survival':
                        self.create_drop(block, texture)
                    # Permitir quebrar qualquer outro bloco, incluindo STONE
                    self.model.remove_block(block)
        else:
            self.set_exclusive_mouse(True)

    def on_mouse_motion(self, x, y, dx, dy):
        """ Called when the player moves the mouse.

        Parameters
        ----------
        x, y : int
            The coordinates of the mouse click. Always center of the screen if
            the mouse is captured.
        dx, dy : float
            The movement of the mouse.

        """
        if self.exclusive:
            m = 0.15
            x, y = self.rotation
            x, y = x + dx * m, y + dy * m
            y = max(-90, min(90, y))
            self.rotation = (x, y)

    def on_key_press(self, symbol, modifiers):
        """ Called when the player presses a key. See pyglet docs for key
        mappings.

        Parameters
        ----------
        symbol : int
            Number representing the key that was pressed.
        modifiers : int
            Number representing any modifying keys that were pressed.

        """
        if symbol == key.W:
            self.strafe[0] -= 1
        elif symbol == key.S:
            self.strafe[0] += 1
        elif symbol == key.A:
            self.strafe[1] -= 1
        elif symbol == key.D:
            self.strafe[1] += 1
        elif symbol == key.SPACE:
            if self.dy == 0:
                self.dy = JUMP_SPEED
        elif symbol == key.ESCAPE:
            if self.chat_open:
                # Fechar chat sem enviar mensagem
                self.chat_open = False
                self.chat_message = ""
                if not self.crafting_open:
                    self.set_exclusive_mouse(True)
            elif self.crafting_open:
                # Fechar menu de crafting
                self.crafting_open = False
                self.set_exclusive_mouse(True)
            else:
                self.set_exclusive_mouse(False)
        elif symbol == key.TAB:
            self.flying = not self.flying
        elif symbol == key.T:
            # Abrir/fechar chat
            if not self.chat_open:
                self.chat_open = True
                self.chat_message = ""
                self.set_exclusive_mouse(False)  # Liberar mouse para digitar
            else:
                # Se já estiver aberto, enviar mensagem se houver texto
                if self.chat_message.strip():
                    self.send_chat_message(self.chat_message.strip())
                self.chat_open = False
                self.chat_message = ""
                if not self.crafting_open:
                    self.set_exclusive_mouse(True)  # Recapturar mouse
        elif symbol == key.BACKSPACE and self.chat_open:
            # Backspace no chat
            if len(self.chat_message) > 0:
                self.chat_message = self.chat_message[:-1]
        elif symbol == key.ENTER and self.chat_open:
            # Enter para enviar mensagem
            if self.chat_message.strip():
                self.send_chat_message(self.chat_message.strip())
            self.chat_open = False
            self.chat_message = ""
            if not self.crafting_open:
                self.set_exclusive_mouse(True)
        elif symbol in self.block_map:
            # No modo Survival, selecionar da hotbar
            if self.game_mode == 'survival':
                # Mapear tecla para slot da hotbar (1-9 -> 0-8)
                slot = (symbol - self.num_keys[0]) % 9
                self.hotbar_selected = slot
                # Selecionar bloco do inventário se houver
                if self.inventory[slot] is not None:
                    self.block = self.inventory[slot]['texture']
                else:
                    self.block = None  # Slot vazio
            else:
                # Modo Creative: selecionar bloco diretamente (blocos infinitos)
                self.block = self.block_map[symbol]
                self.hotbar_selected = (symbol - self.num_keys[0]) % 9  # Atualizar hotbar visual

    def on_text(self, text):
        """ Captura texto digitado quando o chat está aberto.
        
        Parameters
        ----------
        text : str
            Texto digitado pelo usuário.
        """
        if not self.chat_open:
            return
        
        # Processar caracteres especiais
        if text == '\r' or text == '\n':  # Enter
            if self.chat_message.strip():
                self.send_chat_message(self.chat_message.strip())
            self.chat_open = False
            self.chat_message = ""
            if not self.crafting_open:
                self.set_exclusive_mouse(True)
        elif text == '\b':  # Backspace
            if len(self.chat_message) > 0:
                self.chat_message = self.chat_message[:-1]
        elif text == '\x1b':  # ESC (já tratado em on_key_press, mas por segurança)
            self.chat_open = False
            self.chat_message = ""
            if not self.crafting_open:
                self.set_exclusive_mouse(True)
        else:
            # Adicionar caractere à mensagem (limitar tamanho)
            if len(self.chat_message) < 100:  # Limite de 100 caracteres
                self.chat_message += text
    
    def send_chat_message(self, message):
        """ Adiciona uma mensagem ao histórico do chat.
        
        Parameters
        ----------
        message : str
            Mensagem a ser enviada.
        """
        formatted_message = f"{self.player_name}: {message}"
        # Armazenar mensagem com timestamp (mensagem, tempo_de_envio)
        self.chat_history.append((formatted_message, time.time()))
        
        # Limitar histórico ao máximo de mensagens
        if len(self.chat_history) > self.max_chat_history:
            self.chat_history.pop(0)  # Remover mensagem mais antiga
    
    def on_key_release(self, symbol, modifiers):
        """ Called when the player releases a key. See pyglet docs for key
        mappings.

        Parameters
        ----------
        symbol : int
            Number representing the key that was pressed.
        modifiers : int
            Number representing any modifying keys that were pressed.

        """
        if symbol == key.W:
            self.strafe[0] += 1
        elif symbol == key.S:
            self.strafe[0] -= 1
        elif symbol == key.A:
            self.strafe[1] += 1
        elif symbol == key.D:
            self.strafe[1] -= 1

    def on_resize(self, width, height):
        """ Called when the window is resized to a new `width` and `height`.

        """
        # label - criar se não existir, ou atualizar se existir
        if not hasattr(self, 'label') or self.label is None:
            self.label = pyglet.text.Label('', font_name='Arial', font_size=18,
                x=10, y=height - 10, anchor_x='left', anchor_y='top',
                color=(0, 0, 0, 255))
        else:
            self.label.y = height - 10
        # reticle - garantir que existe antes de usar
        if hasattr(self, 'reticle') and self.reticle:
            self.reticle.delete()
        x, y = self.width // 2, self.height // 2
        n = 10
        self.reticle = pyglet.graphics.vertex_list(4,
            ('v2i', (x - n, y, x + n, y, x, y - n, x, y + n))
        )

    def set_2d(self):
        """ Configure OpenGL to draw in 2d.

        """
        width, height = self.get_size()
        glDisable(GL_DEPTH_TEST)
        viewport = self.get_viewport_size()
        glViewport(0, 0, max(1, viewport[0]), max(1, viewport[1]))
        glMatrixMode(GL_PROJECTION)
        glLoadIdentity()
        glOrtho(0, max(1, width), 0, max(1, height), -1, 1)
        glMatrixMode(GL_MODELVIEW)
        glLoadIdentity()

    def set_3d(self):
        """ Configure OpenGL to draw in 3d.

        """
        width, height = self.get_size()
        glEnable(GL_DEPTH_TEST)
        viewport = self.get_viewport_size()
        glViewport(0, 0, max(1, viewport[0]), max(1, viewport[1]))
        glMatrixMode(GL_PROJECTION)
        glLoadIdentity()
        gluPerspective(65.0, width / float(height), 0.1, 60.0)
        glMatrixMode(GL_MODELVIEW)
        glLoadIdentity()
        x, y = self.rotation
        glRotatef(x, 0, 1, 0)
        glRotatef(-y, math.cos(math.radians(x)), 0, math.sin(math.radians(x)))
        x, y, z = self.position
        glTranslatef(-x, -y, -z)

    def draw_mobs(self):
        """ Desenha os mobs no mundo (modo Survival).
        """
        if self.game_mode != 'survival':
            return
        
        for mob in self.mobs:
            x, y, z = mob['position']
            
            # Desenhar mob como um cubo colorido
            # Pig = rosa, Cow = marrom
            if mob['type'] == 'pig':
                glColor3f(1.0, 0.7, 0.8)  # Rosa
            else:  # cow
                glColor3f(0.6, 0.4, 0.2)  # Marrom
            
            # Desenhar cubo representando o mob
            vertex_data = cube_vertices(x, y, z, 0.3)  # Mobs são menores que blocos
            pyglet.graphics.draw(24, GL_QUADS, ('v3f/static', vertex_data))
    
    def texture_to_tuple(self, tex):
        """ Converte uma textura (lista de floats) em tupla para comparação.
        """
        # tex_coords retorna uma lista plana de floats, então apenas convertemos para tupla
        return tuple(tex)
    
    def can_craft(self, recipe):
        """ Verifica se o jogador tem os ingredientes necessários para craftar.
        
        Parameters
        ----------
        recipe : dict
            Receita com 'ingredients' e 'result_count'.
            
        Returns
        -------
        can_craft : bool
            True se pode craftar, False caso contrário.
        """
        if self.game_mode != 'survival':
            return True  # Creative pode craftar qualquer coisa
        
        # Contar itens no inventário (usar tuplas como chaves)
        inventory_items = {}
        for slot in self.inventory.values():
            if slot is not None:
                texture = slot['texture']
                texture_key = self.texture_to_tuple(texture)
                count = slot['count']
                if texture_key not in inventory_items:
                    inventory_items[texture_key] = 0
                inventory_items[texture_key] += count
        
        # Verificar se tem todos os ingredientes
        for ingredient_texture, required_count in recipe['ingredients']:
            ingredient_key = self.texture_to_tuple(ingredient_texture)
            available = inventory_items.get(ingredient_key, 0)
            if available < required_count:
                return False
        
        return True
    
    def craft_item(self, result_texture, recipe):
        """ Crafta um item usando os ingredientes do inventário.
        
        Parameters
        ----------
        result_texture : list
            Textura do item resultante.
        recipe : dict
            Receita com 'ingredients' e 'result_count'.
            
        Returns
        -------
        success : bool
            True se craftou com sucesso, False caso contrário.
        """
        if self.game_mode != 'survival':
            # Creative: adicionar item diretamente
            self.add_to_inventory(result_texture)
            return True
        
        # Verificar se pode craftar
        if not self.can_craft(recipe):
            return False
        
        # Remover ingredientes do inventário
        for ingredient_texture, required_count in recipe['ingredients']:
            remaining = required_count
            # Procurar e remover dos slots
            for slot_id in xrange(9):
                if self.inventory[slot_id] is not None:
                    # Comparar texturas convertendo para tupla
                    slot_texture_key = self.texture_to_tuple(self.inventory[slot_id]['texture'])
                    ingredient_key = self.texture_to_tuple(ingredient_texture)
                    if slot_texture_key == ingredient_key:
                        to_remove = min(remaining, self.inventory[slot_id]['count'])
                        self.inventory[slot_id]['count'] -= to_remove
                        remaining -= to_remove
                        if self.inventory[slot_id]['count'] <= 0:
                            self.inventory[slot_id] = None
                        if remaining <= 0:
                            break
        
        # Adicionar resultado ao inventário
        for _ in xrange(recipe['result_count']):
            self.add_to_inventory(result_texture)
        
        return True
    
    def handle_crafting_click(self, x, y, button):
        """ Processa cliques no menu de crafting.
        
        Parameters
        ----------
        x, y : int
            Coordenadas do clique.
        button : int
            Botão do mouse pressionado.
        """
        if button != mouse.LEFT:
            return
        
        width, height = self.get_size()
        recipe_y = height - 150
        recipe_spacing = 50
        craft_button_x = width // 2 + 100
        craft_button_width = 80
        craft_button_height = 30
        
        # Verificar clique em cada botão de craftar
        recipe_index = 0
        for result_texture_tuple, recipe in self.crafting_recipes.items():
            recipe_y_pos = recipe_y - (recipe_index * recipe_spacing)
            
            # Verificar se clicou no botão
            if (craft_button_x <= x <= craft_button_x + craft_button_width and
                recipe_y_pos - craft_button_height // 2 <= y <= recipe_y_pos + craft_button_height // 2):
                # Tentar craftar (usar a textura original do dicionário)
                if self.can_craft(recipe):
                    self.craft_item(recipe['texture'], recipe)
                break
            
            recipe_index += 1
    
    def draw_crafting_menu(self):
        """ Desenha o menu de crafting.
        """
        if not self.crafting_open:
            return
        
        self.set_2d()
        width, height = self.get_size()
        
        # Fundo semi-transparente
        glColor4f(0.1, 0.1, 0.1, 0.9)
        pyglet.graphics.draw(4, GL_QUADS,
            ('v2f', (0, 0, width, 0, width, height, 0, height)))
        
        # Título
        title_label = pyglet.text.Label(
            'Crafting Table',
            font_name='Arial',
            font_size=32,
            x=width // 2,
            y=height - 50,
            anchor_x='center',
            anchor_y='center',
            color=(255, 255, 255, 255)
        )
        title_label.draw()
        
        # Lista de receitas
        recipe_y = height - 150
        recipe_spacing = 50
        recipe_index = 0
        
        for result_texture_tuple, recipe in self.crafting_recipes.items():
            recipe_y_pos = recipe_y - (recipe_index * recipe_spacing)
            
            # Nome do item (usar a textura original do dicionário)
            result_texture = recipe['texture']
            item_name = self.get_item_name(result_texture)
            can_craft = self.can_craft(recipe)
            item_color = (200, 200, 200, 255) if can_craft else (100, 100, 100, 255)
            
            recipe_label = pyglet.text.Label(
                f'{item_name} x{recipe["result_count"]}',
                font_name='Arial',
                font_size=18,
                x=width // 2 - 200,
                y=recipe_y_pos,
                anchor_x='left',
                anchor_y='center',
                color=item_color
            )
            recipe_label.draw()
            
            # Botão de craftar
            craft_button_x = width // 2 + 100
            craft_button_y = recipe_y_pos
            craft_button_width = 80
            craft_button_height = 30
            
            # Fundo do botão
            if can_craft:
                glColor4f(0.2, 0.6, 0.2, 0.8)
            else:
                glColor4f(0.3, 0.3, 0.3, 0.8)
            
            pyglet.graphics.draw(4, GL_QUADS,
                ('v2f', (craft_button_x, craft_button_y - craft_button_height // 2,
                         craft_button_x + craft_button_width, craft_button_y - craft_button_height // 2,
                         craft_button_x + craft_button_width, craft_button_y + craft_button_height // 2,
                         craft_button_x, craft_button_y + craft_button_height // 2)))
            
            # Texto do botão
            button_label = pyglet.text.Label(
                'Craftar' if can_craft else 'Sem itens',
                font_name='Arial',
                font_size=14,
                x=craft_button_x + craft_button_width // 2,
                y=craft_button_y,
                anchor_x='center',
                anchor_y='center',
                color=(255, 255, 255, 255)
            )
            button_label.draw()
            
            recipe_index += 1
        
        # Instrução para fechar
        close_label = pyglet.text.Label(
            'Pressione ESC para fechar',
            font_name='Arial',
            font_size=14,
            x=width // 2,
            y=50,
            anchor_x='center',
            anchor_y='center',
            color=(150, 150, 150, 255)
        )
        close_label.draw()
    
    def get_item_name(self, texture):
        """ Retorna o nome do item baseado na textura.
        
        Parameters
        ----------
        texture : list
            Textura do item.
            
        Returns
        -------
        name : str
            Nome do item.
        """
        if texture == GRASS:
            return 'Grama'
        elif texture == STONE:
            return 'Pedra'
        elif texture == MADEIRA:
            return 'Madeira'
        elif texture == MADEIRA_COPA:
            return 'Madeira Copa'
        elif texture == BRICK:
            return 'Tijolo'
        elif texture == CARVAO:
            return 'Carvão'
        elif texture == DIAMANTE:
            return 'Diamante'
        elif texture == GRAVEL:
            return 'Cascalho'
        elif texture == SAND:
            return 'Areia'
        elif texture == TNT:
            return 'TNT'
        elif texture == CRAFTING_TABLE:
            return 'Mesa de Crafting'
        else:
            return 'Item'
    
    def get_sky_color(self):
        """ Retorna a cor do céu baseada no tempo do dia.
        
        Returns
        -------
        color : tuple of len 4
            Cor RGBA do céu.
        """
        # day_time: 0.0 = meio-dia, 0.25 = pôr do sol, 0.5 = meia-noite, 0.75 = nascer do sol
        # Calcular brilho baseado no tempo do dia
        if self.day_time < 0.25:
            # Dia (0.0 a 0.25)
            brightness = 1.0 - (self.day_time / 0.25) * 0.3
        elif self.day_time < 0.5:
            # Noite (0.25 a 0.5)
            brightness = 0.2 + ((self.day_time - 0.25) / 0.25) * 0.1
        elif self.day_time < 0.75:
            # Noite para dia (0.5 a 0.75)
            brightness = 0.3 - ((self.day_time - 0.5) / 0.25) * 0.1
        else:
            # Dia (0.75 a 1.0)
            brightness = 0.2 + ((self.day_time - 0.75) / 0.25) * 0.8
        
        # Cor do céu (azul durante o dia, escuro à noite)
        r = 0.5 * brightness
        g = 0.69 * brightness
        b = 1.0 * brightness
        return (r, g, b, 1.0)

    def on_draw(self):
        """ Called by pyglet to draw the canvas.

        """
        # Atualizar cor do céu baseado no ciclo dia/noite
        sky_color = self.get_sky_color()
        glClearColor(*sky_color)
        
        # Se o menu de crafting estiver aberto, desenhar apenas o menu
        if self.crafting_open:
            self.clear()
            self.draw_crafting_menu()
            return
        
        self.clear()
        self.set_3d()
        glColor3d(1, 1, 1)
        self.model.batch.draw()
        # Desenhar mobs no modo Survival
        if self.game_mode == 'survival':
            self.draw_mobs()
        self.draw_focused_block()
        self.set_2d()
        self.draw_label()
        # Desenhar elementos do modo Survival
        if self.game_mode == 'survival':
            self.draw_health()
        # Hotbar é desenhada em ambos os modos
        self.draw_hotbar()
        self.draw_selected_block_name()
        self.draw_chat()
        self.draw_reticle()

    def draw_focused_block(self):
        """ Draw black edges around the block that is currently under the
        crosshairs.

        """
        vector = self.get_sight_vector()
        block = self.model.hit_test(self.position, vector)[0]
        if block:
            x, y, z = block
            vertex_data = cube_vertices(x, y, z, 0.51)
            glColor3d(0, 0, 0)
            glPolygonMode(GL_FRONT_AND_BACK, GL_LINE)
            pyglet.graphics.draw(24, GL_QUADS, ('v3f/static', vertex_data))
            glPolygonMode(GL_FRONT_AND_BACK, GL_FILL)

    def draw_label(self):
        """ Draw the label in the top left of the screen.

        """
        if not hasattr(self, 'label') or self.label is None:
            return
        x, y, z = self.position
        self.label.text = '%02d (%.2f, %.2f, %.2f) %d / %d' % (
            pyglet.clock.get_fps(), x, y, z,
            len(self.model._shown), len(self.model.world))
        self.label.draw()

    def draw_reticle(self):
        """ Draw the crosshairs in the center of the screen.

        """
        if not hasattr(self, 'reticle') or self.reticle is None:
            return
        glColor3d(0, 0, 0)
        self.reticle.draw(GL_LINES)
    
    def draw_hotbar(self):
        """ Desenha a hotbar (Survival mostra inventário, Creative mostra seleção de blocos).
        """
        
        self.set_2d()
        width, height = self.get_size()
        hotbar_y = 20
        hotbar_width = 180
        hotbar_height = 22
        slot_width = 20
        slot_height = 20
        start_x = (width - hotbar_width) // 2
        
        # Desenhar fundo da hotbar
        glColor4f(0.2, 0.2, 0.2, 0.8)
        pyglet.graphics.draw(4, GL_QUADS,
            ('v2f', (start_x, hotbar_y, start_x + hotbar_width, hotbar_y,
                     start_x + hotbar_width, hotbar_y + hotbar_height,
                     start_x, hotbar_y + hotbar_height)))
        
        # Desenhar slots
        for i in xrange(9):
            slot_x = start_x + 2 + i * (slot_width + 2)
            slot_y = hotbar_y + 1
            
            # Destaque do slot selecionado
            if i == self.hotbar_selected:
                glColor4f(1.0, 1.0, 1.0, 0.5)
                pyglet.graphics.draw(4, GL_QUADS,
                    ('v2f', (slot_x - 1, slot_y - 1, slot_x + slot_width + 1, slot_y - 1,
                             slot_x + slot_width + 1, slot_y + slot_height + 1,
                             slot_x - 1, slot_y + slot_height + 1)))
            
            # Borda do slot
            glColor4f(0.5, 0.5, 0.5, 1.0)
            pyglet.graphics.draw(4, GL_LINE_LOOP,
                ('v2f', (slot_x, slot_y, slot_x + slot_width, slot_y,
                         slot_x + slot_width, slot_y + slot_height,
                         slot_x, slot_y + slot_height)))
            
            # Item no slot
            if self.game_mode == 'survival':
                if self.inventory[i] is not None:
                    # Mostrar contagem do item
                    count_label = pyglet.text.Label(
                        str(self.inventory[i]['count']),
                        font_name='Arial',
                        font_size=10,
                        x=slot_x + slot_width - 2,
                        y=slot_y + 2,
                        anchor_x='right',
                        anchor_y='bottom',
                        color=(255, 255, 255, 255)
                    )
                    count_label.draw()
            else:
                # Modo Creative: mostrar bloco selecionado
                if i < len(self.num_keys):
                    block_texture = self.block_map.get(self.num_keys[i])
                    if block_texture == self.block:
                        # Slot selecionado - mostrar indicador
                        glColor4f(1.0, 1.0, 1.0, 0.3)
                        pyglet.graphics.draw(4, GL_QUADS,
                            ('v2f', (slot_x, slot_y, slot_x + slot_width, slot_y,
                                     slot_x + slot_width, slot_y + slot_height,
                                     slot_x, slot_y + slot_height)))
    
    def draw_selected_block_name(self):
        """ Desenha o nome do bloco selecionado acima da hotbar.
        """
        if self.block is None:
            return
        
        self.set_2d()
        width, height = self.get_size()
        
        # Posição acima da hotbar
        hotbar_y = 20
        hotbar_height = 22
        name_y = hotbar_y + hotbar_height + 10
        
        # Obter nome do bloco
        block_name = self.get_item_name(self.block)
        
        # Desenhar fundo semi-transparente para melhor legibilidade
        text_width = len(block_name) * 8  # Aproximação da largura do texto
        text_height = 20
        bg_x = (width - text_width) // 2 - 10
        bg_y = name_y - 5
        
        glColor4f(0.0, 0.0, 0.0, 0.6)
        pyglet.graphics.draw(4, GL_QUADS,
            ('v2f', (bg_x, bg_y, bg_x + text_width + 20, bg_y,
                     bg_x + text_width + 20, bg_y + text_height,
                     bg_x, bg_y + text_height)))
        
        # Desenhar texto do nome do bloco
        name_label = pyglet.text.Label(
            block_name,
            font_name='Arial',
            font_size=16,
            x=width // 2,
            y=name_y,
            anchor_x='center',
            anchor_y='center',
            color=(255, 255, 255, 255)
        )
        name_label.draw()
    
    def draw_chat(self):
        """ Desenha o chat na tela (histórico e campo de entrada).
        """
        self.set_2d()
        width, height = self.get_size()
        
        # Posição do chat (canto inferior esquerdo)
        chat_x = 10
        chat_y = 10
        chat_width = width // 3  # Largura do chat (1/3 da tela)
        chat_line_height = 20
        max_visible_lines = 5  # Número máximo de linhas visíveis no histórico
        message_lifetime = 10.0  # Tempo de vida das mensagens em segundos
        
        # Filtrar mensagens antigas (mais de 10 segundos)
        current_time = time.time()
        self.chat_history = [(msg, timestamp) for msg, timestamp in self.chat_history 
                             if current_time - timestamp < message_lifetime]
        
        # Desenhar histórico de mensagens (últimas 5 mensagens)
        if self.chat_history:
            # Mostrar apenas as últimas mensagens (extrair apenas o texto)
            visible_history = [msg for msg, _ in self.chat_history[-max_visible_lines:]]
            
            for i, message in enumerate(visible_history):
                y_pos = chat_y + (len(visible_history) - i) * chat_line_height
                
                # Fundo semi-transparente para cada mensagem
                text_width = len(message) * 7  # Aproximação da largura
                bg_x = chat_x
                bg_y = y_pos - 2
                
                glColor4f(0.0, 0.0, 0.0, 0.5)
                pyglet.graphics.draw(4, GL_QUADS,
                    ('v2f', (bg_x, bg_y, bg_x + text_width + 10, bg_y,
                             bg_x + text_width + 10, bg_y + chat_line_height,
                             bg_x, bg_y + chat_line_height)))
                
                # Texto da mensagem
                message_label = pyglet.text.Label(
                    message,
                    font_name='Arial',
                    font_size=12,
                    x=chat_x + 5,
                    y=y_pos,
                    anchor_x='left',
                    anchor_y='center',
                    color=(255, 255, 255, 255)
                )
                message_label.draw()
        
        # Desenhar campo de entrada quando o chat estiver aberto
        if self.chat_open:
            visible_count = min(len(self.chat_history), max_visible_lines)
            input_y = chat_y + visible_count * chat_line_height + chat_line_height + 5
            
            # Fundo do campo de entrada
            input_width = chat_width
            input_height = chat_line_height + 4
            
            glColor4f(0.0, 0.0, 0.0, 0.8)
            pyglet.graphics.draw(4, GL_QUADS,
                ('v2f', (chat_x, input_y, chat_x + input_width, input_y,
                         chat_x + input_width, input_y + input_height,
                         chat_x, input_y + input_height)))
            
            # Borda do campo de entrada
            glColor4f(1.0, 1.0, 1.0, 0.8)
            pyglet.graphics.draw(4, GL_LINE_LOOP,
                ('v2f', (chat_x, input_y, chat_x + input_width, input_y,
                         chat_x + input_width, input_y + input_height,
                         chat_x, input_y + input_height)))
            
            # Texto do campo de entrada (com cursor piscante)
            input_text = self.chat_message + ("|" if int(pyglet.clock.get_default().time() * 2) % 2 == 0 else "")
            input_label = pyglet.text.Label(
                input_text,
                font_name='Arial',
                font_size=14,
                x=chat_x + 5,
                y=input_y + input_height // 2,
                anchor_x='left',
                anchor_y='center',
                color=(255, 255, 255, 255)
            )
            input_label.draw()
    
    def draw_health(self):
        """ Desenha a barra de vida no modo Survival.
        """
        if self.game_mode != 'survival' or self.health is None:
            return
        
        self.set_2d()
        width, height = self.get_size()
        health_bar_x = 10
        health_bar_y = height - 30
        health_bar_width = 200
        health_bar_height = 10
        
        # Fundo da barra (vermelho)
        glColor4f(0.8, 0.0, 0.0, 0.8)
        pyglet.graphics.draw(4, GL_QUADS,
            ('v2f', (health_bar_x, health_bar_y, health_bar_x + health_bar_width, health_bar_y,
                     health_bar_x + health_bar_width, health_bar_y + health_bar_height,
                     health_bar_x, health_bar_y + health_bar_height)))
        
        # Vida atual (verde)
        health_percent = float(self.health) / float(self.max_health)
        glColor4f(0.0, 0.8, 0.0, 0.8)
        current_width = health_bar_width * health_percent
        pyglet.graphics.draw(4, GL_QUADS,
            ('v2f', (health_bar_x, health_bar_y, health_bar_x + current_width, health_bar_y,
                     health_bar_x + current_width, health_bar_y + health_bar_height,
                     health_bar_x, health_bar_y + health_bar_height)))
        
        # Texto da vida
        health_label = pyglet.text.Label(
            f'{self.health}/{self.max_health}',
            font_name='Arial',
            font_size=12,
            x=health_bar_x + health_bar_width // 2,
            y=health_bar_y + health_bar_height // 2,
            anchor_x='center',
            anchor_y='center',
            color=(255, 255, 255, 255)
        )
        health_label.draw()


def setup_fog():
    """ Configure the OpenGL fog properties.

    """
    # Enable fog. Fog "blends a fog color with each rasterized pixel fragment's
    # post-texturing color."
    glEnable(GL_FOG)
    # Set the fog color.
    glFogfv(GL_FOG_COLOR, (GLfloat * 4)(0.5, 0.69, 1.0, 1))
    # Say we have no preference between rendering speed and quality.
    glHint(GL_FOG_HINT, GL_DONT_CARE)
    # Specify the equation used to compute the blending factor.
    glFogi(GL_FOG_MODE, GL_LINEAR)
    # How close and far away fog starts and ends. The closer the start and end,
    # the denser the fog in the fog range.
    glFogf(GL_FOG_START, 20.0)
    glFogf(GL_FOG_END, 60.0)


def setup():
    """ Basic OpenGL configuration.

    """
    # Set the color of "clear", i.e. the sky, in rgba.
    glClearColor(0.5, 0.69, 1.0, 1)
    # Enable culling (not rendering) of back-facing facets -- facets that aren't
    # visible to you.
    glEnable(GL_CULL_FACE)
    # Set the texture minification/magnification function to GL_NEAREST (nearest
    # in Manhattan distance) to the specified texture coordinates. GL_NEAREST
    # "is generally faster than GL_LINEAR, but it can produce textured images
    # with sharper edges because the transition between texture elements is not
    # as smooth."
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST)
    setup_fog()


# Imagem de fundo do menu em base64
MENU_BACKGROUND_BASE64 = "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"


class MenuWindow(pyglet.window.Window):
    """ Janela do menu principal do jogo.
    """
    
    def __init__(self, *args, **kwargs):
        super(MenuWindow, self).__init__(*args, **kwargs)
        
        self.state = 'menu'  # 'menu', 'help', 'mode_selection', 'game'
        self.game_window = None
        self.should_start_game = False  # Flag para iniciar jogo ao fechar
        self.selected_mode = None  # 'creative' ou 'survival'
        
        # Decodificar imagem de fundo
        try:
            img_data = base64.b64decode(MENU_BACKGROUND_BASE64)
            img_stream = io.BytesIO(img_data)
            self.background_image = image.load('', file=img_stream)
        except:
            # Se falhar, usar cor sólida
            self.background_image = None
        
        # Criar labels
        self.title_label = pyglet.text.Label(
            'PhytonCraft',
            font_name='Arial',
            font_size=48,
            x=self.width // 2,
            y=self.height - 150,
            anchor_x='center',
            anchor_y='center',
            color=(255, 255, 255, 255)
        )
        
        # Botão Play
        self.play_label = pyglet.text.Label(
            'Play',
            font_name='Arial',
            font_size=32,
            x=self.width // 2,
            y=self.height // 2 + 30,
            anchor_x='center',
            anchor_y='center',
            color=(200, 200, 200, 255)
        )
        
        # Botão Help
        self.help_label = pyglet.text.Label(
            'Help',
            font_name='Arial',
            font_size=32,
            x=self.width // 2,
            y=self.height // 2 - 30,
            anchor_x='center',
            anchor_y='center',
            color=(200, 200, 200, 255)
        )
        
        # Versão
        self.version_label = pyglet.text.Label(
            'Version: Classic 0.10',
            font_name='Arial',
            font_size=12,
            x=10,
            y=10,
            anchor_x='left',
            anchor_y='bottom',
            color=(150, 150, 150, 255)
        )
        
        # Texto de ajuda
        self.help_text = """CONTROLES E AÇÕES

MOVIMENTO:
- W, A, S, D: Mover (frente, esquerda, trás, direita)
- Espaço: Pular
- Tab: Alternar modo voo
- Mouse: Olhar ao redor

AÇÕES:
- Botão Esquerdo: Quebrar bloco
- Botão Direito: Colocar bloco
- ESC: Liberar mouse

BLOCOS (Teclas Numéricas):
1 - Grama (Grass)
2 - Pedra (Stone)
3 - TNT
4 - Madeira
5 - Madeira Copa
6 - Tijolo (Brick)
7 - Cascalho (Gravel)
8 - Carvão
9 - Diamante
0 - Areia (Sand)

DICAS:
- TNT explode após 3 segundos quando ativada
- Água não é sólida, você pode atravessar
- Explore o mundo para encontrar recursos raros
- Use o modo voo (Tab) para explorar mais rápido

Pressione ESC para voltar ao menu"""
        
        self.help_label_text = pyglet.text.Label(
            self.help_text,
            font_name='Arial',
            font_size=14,
            x=20,
            y=self.height - 20,
            anchor_x='left',
            anchor_y='top',
            color=(255, 255, 255, 255),
            width=self.width - 40,
            multiline=True
        )
        
        # Labels para seleção de modo
        self.mode_title_label = pyglet.text.Label(
            'Selecione o Modo',
            font_name='Arial',
            font_size=36,
            x=self.width // 2,
            y=self.height - 150,
            anchor_x='center',
            anchor_y='center',
            color=(255, 255, 255, 255)
        )
        
        self.creative_label = pyglet.text.Label(
            'Creative',
            font_name='Arial',
            font_size=32,
            x=self.width // 2,
            y=self.height // 2 + 30,
            anchor_x='center',
            anchor_y='center',
            color=(200, 200, 200, 255)
        )
        
        self.survival_label = pyglet.text.Label(
            'Survival',
            font_name='Arial',
            font_size=32,
            x=self.width // 2,
            y=self.height // 2 - 30,
            anchor_x='center',
            anchor_y='center',
            color=(200, 200, 200, 255)
        )
    
    def on_draw(self):
        """ Desenha a janela do menu.
        """
        self.clear()
        
        if self.state == 'menu':
            # Desenhar fundo
            if self.background_image:
                self.background_image.blit(0, 0, width=self.width, height=self.height)
            else:
                glClearColor(0.1, 0.1, 0.2, 1)
            
            # Desenhar título e botões
            self.title_label.draw()
            self.play_label.draw()
            self.help_label.draw()
            self.version_label.draw()
        
        elif self.state == 'help':
            # Desenhar tela de ajuda
            glClearColor(0.05, 0.05, 0.15, 1)
            self.help_label_text.draw()
            self.version_label.draw()
        
        elif self.state == 'mode_selection':
            # Desenhar tela de seleção de modo
            if self.background_image:
                self.background_image.blit(0, 0, width=self.width, height=self.height)
            else:
                glClearColor(0.1, 0.1, 0.2, 1)
            
            self.mode_title_label.draw()
            self.creative_label.draw()
            self.survival_label.draw()
            self.version_label.draw()
    
    def on_mouse_press(self, x, y, button, modifiers):
        """ Detecta cliques nos botões.
        """
        if self.state == 'menu':
            # Verificar clique no botão Play
            play_x = self.width // 2
            play_y = self.height // 2 + 30
            if abs(x - play_x) < 100 and abs(y - play_y) < 20:
                self.start_game()
            
            # Verificar clique no botão Help
            help_x = self.width // 2
            help_y = self.height // 2 - 30
            if abs(x - help_x) < 100 and abs(y - help_y) < 20:
                self.state = 'help'
        
        elif self.state == 'help':
            # Qualquer clique volta ao menu
            self.state = 'menu'
        
        elif self.state == 'mode_selection':
            # Verificar clique no botão Creative
            creative_x = self.width // 2
            creative_y = self.height // 2 + 30
            if abs(x - creative_x) < 100 and abs(y - creative_y) < 20:
                self.start_game_with_mode('creative')
            
            # Verificar clique no botão Survival
            survival_x = self.width // 2
            survival_y = self.height // 2 - 30
            if abs(x - survival_x) < 100 and abs(y - survival_y) < 20:
                self.start_game_with_mode('survival')
    
    def on_key_press(self, symbol, modifiers):
        """ Detecta teclas pressionadas.
        """
        if symbol == key.ESCAPE:
            if self.state == 'help':
                self.state = 'menu'
            elif self.state == 'game' and self.game_window:
                self.close_game()
        elif symbol == key.ENTER and self.state == 'menu':
            self.state = 'mode_selection'
        elif symbol == key.ENTER and self.state == 'mode_selection':
            # Enter seleciona Creative por padrão
            self.start_game_with_mode('creative')
        elif symbol == key.H and self.state == 'menu':
            self.state = 'help'
        elif symbol == key.ESCAPE and self.state == 'mode_selection':
            self.state = 'menu'
    
    def start_game(self):
        """ Mostra a tela de seleção de modo.
        """
        self.state = 'mode_selection'
    
    def start_game_with_mode(self, mode):
        """ Inicia o jogo com o modo especificado.
        
        Parameters
        ----------
        mode : str
            'creative' ou 'survival'
        """
        self.selected_mode = mode
        # Criar janela do jogo com o modo especificado
        game_window = Window(width=800, height=600, caption='PhytonCraft', resizable=True, game_mode=mode)
        game_window.set_exclusive_mouse(True)
        
        # Esconder o menu (não fechar, para manter o loop ativo)
        self.set_visible(False)
    
    def close_game(self):
        """ Fecha o jogo e volta ao menu.
        """
        if self.game_window:
            self.game_window.close()
            self.game_window = None
        self.state = 'menu'


def main():
    # Iniciar com o menu principal
    menu = MenuWindow(width=800, height=600, caption='PhytonCraft', resizable=True)
    pyglet.app.run()


if __name__ == '__main__':
    main()
