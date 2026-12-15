import json
import math

def getSolutionScore(solution_txt, dataset_txt):
    """Cette fonction est exactement celle qui évalue la solution sur le serveur. 
    Il n'est pas nécessaire de s'en servir, mais peut éventuellement vous aider à débugger votre solution en local.
    
    Evaluate the solution and return a tuple (score, isValid, error_message).

    Arguments:
    solution_txt -- the solution to be evaluated (JSON string)
    dataset_txt -- the dataset for which the solution is made (JSON string)
    """
    try:
        dataset = json.loads(dataset_txt)
    except:
        return 0, False, 'Erreur lors de la lecture du jeu de données. Merci de contacter les organisateurs du concours.'
    
    # Parse solution
    try:
        solution = json.loads(solution_txt)
    except:
        return 0, False, 'Le fichier soumis n’est pas un JSON valide'
    
    if 'antennas' not in solution:
        return 0, False, 'Le fichier soumis ne contient pas la clé "antennas"'
    if not isinstance(solution['antennas'], list):
        return 0, False, '"antennas" n’est pas une liste'
    
    # Define antenna types
    antenna_types = {
        'Nano': {'range': 50, 'capacity': 200, 'cost_on_building': 5_000, 'cost_off_building': 6_000},
        'Spot': {'range': 100, 'capacity': 800, 'cost_on_building': 15_000, 'cost_off_building': 20_000},
        'Density': {'range': 150, 'capacity': 5_000, 'cost_on_building': 30_000, 'cost_off_building': 50_000},
        'MaxRange': {'range': 400, 'capacity': 3_500, 'cost_on_building': 40_000, 'cost_off_building': 50_000}
    }
    
    # Create building map
    building_map = {}
    building_positions = {}
    for building in dataset['buildings']:
        building_id = building['id']
        building_map[building_id] = building
        building_positions[(building['x'], building['y'])] = building_id
    
    # Track which buildings are covered
    building_coverage = {}
    total_cost = 0
    
    # Process each antenna
    for i, antenna in enumerate(solution['antennas']):
        # Validate antenna structure
        if 'type' not in antenna:
            return 0, False, f'L’antenne {i} ne contient pas la clé "type"'
        if 'x' not in antenna:
            return 0, False, f'L’antenne {i} ne contient pas la clé "x"'
        if 'y' not in antenna:
            return 0, False, f'L’antenne {i} ne contient pas la clé "y"'
        if 'buildings' not in antenna:
            return 0, False, f'L’antenne {i} ne contient pas la clé "buildings"'
        
        antenna_type = antenna['type']
        if antenna_type not in antenna_types:
            return 0, False, f'L’antenne {i} a un type invalide "{antenna_type}". Types valides : {", ".join(antenna_types.keys())}'
        
        if not isinstance(antenna['x'], int):
            return 0, False, f'L’antenne {i} a une coordonnée x non entière'
        if not isinstance(antenna['y'], int):
            return 0, False, f'L’antenne {i} a une coordonnée y non entière'
        if antenna['x'] < 0 or antenna['y'] < 0:
            return 0, False, f'L’antenne {i} a des coordonnées négatives'
        
        if not isinstance(antenna['buildings'], list):
            return 0, False, f'Antenne {i} : le champ "buildings" n’est pas une liste'
        
        antenna_x = antenna['x']
        antenna_y = antenna['y']
        antenna_spec = antenna_types[antenna_type]
        
        # Determine if antenna is on a building
        is_on_building = (antenna_x, antenna_y) in building_positions
        cost = antenna_spec['cost_on_building'] if is_on_building else antenna_spec['cost_off_building']
        total_cost += cost
        
        # Check coverage and capacity
        total_peak = 0
        total_off_peak = 0
        total_night = 0
        
        for building_id in antenna['buildings']:
            if not isinstance(building_id, int):
                return 0, False, f'Antenne {i} : la liste des bâtiments contient une valeur non entière "{building_id}"'
            
            if building_id not in building_map:
                return 0, False, f'Antenne {i} : le bâtiment {building_id} n’existe pas dans le jeu de données'
            
            # Check if building is already covered
            if building_id in building_coverage:
                return 0, False, f'Le bâtiment {building_id} est relié à plusieurs antennes (antennes {building_coverage[building_id]} et {i})'
            
            building = building_map[building_id]
            building_x = building['x']
            building_y = building['y']
            
            # Check distance (euclidean)
            distance_sq = (antenna_x - building_x) ** 2 + (antenna_y - building_y) ** 2
            if distance_sq > antenna_spec['range'] ** 2:
                return 0, False, f'Antenne {i} en ({antenna_x}, {antenna_y}) : le bâtiment {building_id} en ({building_x}, {building_y}) est hors de portée (distance : {math.sqrt(distance_sq):.2f}, portée maximale : {antenna_spec["range"]})'
            
            # Sum populations for each period
            total_peak += building['populationPeakHours']
            total_off_peak += building['populationOffPeakHours']
            total_night += building['populationNight']
            
            building_coverage[building_id] = i
        
        # Check capacity for each period
        max_load = max(total_peak, total_off_peak, total_night)
        if max_load > antenna_spec['capacity']:
            return 0, False, f'Antenne {i} : capacité dépassée (heures pleines : {total_peak}, heures creuses : {total_off_peak}, nuit : {total_night}, capacité maximale : {antenna_spec["capacity"]})'
    
    # Check that all buildings are covered
    uncovered_buildings = set(building_map.keys()) - set(building_coverage.keys())
    if uncovered_buildings:
        return 0, False, f'Les bâtiments suivants ne sont reliés à aucune antenne : {sorted(uncovered_buildings)}'
    
    # Score is the total cost (lower is better)
    # For ranking, we want lower cost to be better, so the score is just the cost
    success_message = f'Solution valide ! Coût total : {total_cost:,} €'
    
    return total_cost, True, success_message
