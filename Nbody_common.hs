{-# LANGUAGE OverloadedRecordDot #-}

module Nbody_common
( Triple (..), Body(..)
, tripleAdd, tripleSub, tripleScale, tripleSquaredLength, tripleZero
, updateVelocity, updatePosition
, parseCSV, bodiesToStrings
, g, eps, dt
) where

data Triple = Triple !Double !Double !Double deriving (Show, Eq)

-- Adds together two Triples
tripleAdd :: Triple -> Triple -> Triple
tripleAdd (Triple ax ay az) (Triple bx by bz) = Triple (ax+bx) (ay+by) (az+bz)

-- Subtracts one Triple from another
tripleSub :: Triple -> Triple -> Triple
tripleSub (Triple ax ay az) (Triple bx by bz) = Triple (ax-bx) (ay-by) (az-bz)

-- Scales a Triple by a double
tripleScale :: Double -> Triple -> Triple
tripleScale scalar (Triple px py pz) = Triple (px*scalar) (py*scalar) (pz*scalar)

-- Gives the squared length of a triple vector
tripleSquaredLength :: Triple -> Double
tripleSquaredLength (Triple px py pz) = px * px + py * py + pz * pz

data Body = Body
  { pos :: !Triple
  , vel :: !Triple
  , acc :: !Triple
  , mass :: !Double
  } deriving (Show, Eq)

-- Constants
g :: Double
g = 1
eps :: Double
eps = 1e-4
dt :: Double
dt = 0.01
-- For use in empty triples
tripleZero :: Triple
tripleZero = Triple 0 0 0

-- Note that acceleration Triple is initialized to zero
parseBody :: String -> Body
parseBody line =
  case map read (words line) of
    [px, py, pz, vx, vy, vz, m]
      | m > 0 -> Body (Triple px py pz) (Triple vx vy vz) tripleZero m
      | otherwise -> error ("Invalid mass: " ++ line)
    _ -> error ("Invalid row: " ++ line)

-- Takes in the input of CSVs and turns them into a List of Bodies
parseCSV :: String -> [Body]
parseCSV csv = map parseBody (lines csv)

-- Updates velocity of a single body by half a timestep
-- Takes in a body
-- Returns a body
updateVelocity :: Body -> Body
updateVelocity body = body { vel = body.vel `tripleAdd` ( (dt/2) `tripleScale` body.acc) }

-- Updates position of a single body by a timestep
-- Takes in a body
-- Returns a body
updatePosition :: Body -> Body
updatePosition body = body { pos = body.pos `tripleAdd` (dt `tripleScale` body.vel) }

-- Bodies to text
-- Used for saving as output
-- Takes in the snapshot id, list of bodies
-- returns a list of strings
bodiesToStrings :: Int -> [Body] -> [String]
bodiesToStrings snapshotIdx bodies = 
  [ unwords [show snapshotIdx, show px, show py, show pz, show body.mass]
  | body <- bodies
  , let Triple px py pz = body.pos ]

